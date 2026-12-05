"""Durable generation store (append-only JSONL) and the physical cost ledger."""
from __future__ import annotations

import contextlib
import glob
import json
import os
import time
from pathlib import Path

from .common import read_json, read_jsonl, sha256_obj, utc_now, write_json


def cache_key(model_id: str, model_revision: str, tokenizer_revision: str, input_hash: str,
              decode_hash: str, engine_core: dict, seed: int) -> str:
    return sha256_obj({"model_id": model_id, "model_revision": model_revision,
                       "tokenizer_revision": tokenizer_revision, "input_hash": input_hash,
                       "decode_config_hash": decode_hash, "engine": engine_core, "seed": seed})


class DuplicateGenerationError(RuntimeError):
    pass


class GenerationStore:
    """One JSONL file per (pool, model role). Records are never rewritten; a request that
    failed earlier and later succeeds simply gets an additional line."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def all_records(self) -> list[dict]:
        return read_jsonl(self.path)

    def latest(self) -> dict[str, dict]:
        """request_id -> the ok record if one exists, else the latest failed attempt."""
        out: dict[str, dict] = {}
        for rec in self.all_records():
            rid = rec["request_id"]
            prev = out.get(rid)
            if prev is not None and prev.get("status") == "ok":
                if rec.get("status") == "ok":
                    raise DuplicateGenerationError(f"two successful generations for {rid} in {self.path}")
                continue
            out[rid] = rec
        return out

    def append(self, records: list[dict]) -> None:
        if not records:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())


class BudgetExhausted(RuntimeError):
    pass


@contextlib.contextmanager
def dir_lock(path: Path, timeout_s: float = 120.0):
    """Cross-process lock that also works on network file systems: mkdir is atomic."""
    path = Path(path)
    t0 = time.time()
    while True:
        try:
            os.mkdir(path)
            break
        except FileExistsError:
            if time.time() - t0 > timeout_s:   # a holder that died: take the lock over
                with contextlib.suppress(OSError):
                    os.rmdir(path)
                t0 = time.time()
            time.sleep(0.2)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.rmdir(path)


def _committed(data: dict) -> tuple[int, int]:
    """(calls, output tokens) a ledger has spent or reserved, counting an unsettled chunk at its upper bound."""
    t = data.get("totals", {})
    calls = int(t.get("physical_calls", 0))
    tokens = int(t.get("output_tokens", 0)) + int(t.get("interrupted_output_tokens_upper_bound", 0))
    fl = data.get("in_flight")
    if fl:
        calls += int(fl["n_requests"])
        tokens += int(fl["n_requests"]) * int(fl["max_new_tokens"])
    return calls, tokens


def lane_ledger_paths(main_path: Path) -> list[Path]:
    """physical_costs_<lane>.json files next to the main ledger (parallel collection lanes)."""
    main_path = Path(main_path)
    pattern = str(main_path.with_name(main_path.stem + "_*" + main_path.suffix))
    return sorted(Path(p) for p in glob.glob(pattern) if not p.endswith(".tmp"))


def combined_costs(main_path: Path, caps: dict | None = None) -> dict:
    """The main ledger plus every lane ledger, summed (for the report and the analysis job).
    Pass the frozen config's caps: a ledger file stores the caps in force when it was created
    (the pilot ledger of experiment 2 still says 300M tokens; the frozen cap is 700M)."""
    files = [p for p in [Path(main_path), *lane_ledger_paths(main_path)] if p.exists()]
    out = {"files": [p.name for p in files], "totals": {}, "by_run": {}, "stops": [], "interruptions": [],
           "caps": dict(caps) if caps else {}}
    for p in files:
        d = read_json(p, default={}) or {}
        out["caps"] = out["caps"] or d.get("caps", {})
        for k, v in d.get("totals", {}).items():
            out["totals"][k] = out["totals"].get(k, 0) + v
        for run, r in d.get("by_run", {}).items():
            tgt = out["by_run"].setdefault(run, {})
            for k, v in r.items():
                tgt[k] = tgt.get(k, 0) + v
        out["stops"] += d.get("stops", [])
        out["interruptions"] += d.get("interruptions", [])
    return out


class CostLedger:
    """Physical costs of every LLM call made by this project (pilot, formal, retries).
    Cache hits cost nothing; failed attempts count as calls.

    Parallel collection: each lane writes only its own ledger file and passes the other ledger
    files as `peers`; the caps then apply to the sum of all ledgers, with every peer's unsettled
    chunk counted at its upper bound."""

    def __init__(self, path: Path, max_generations: int, max_output_tokens: int, peers: list[Path] = ()):
        self.path = Path(path)
        self.peers = [Path(p) for p in peers if Path(p) != Path(path)]
        self.max_generations = int(max_generations)
        self.max_output_tokens = int(max_output_tokens)
        self.data = read_json(self.path, default=None) or {
            "created": utc_now(),
            "caps": {"max_physical_generations": self.max_generations,
                     "max_physical_output_tokens": self.max_output_tokens},
            "totals": {"physical_calls": 0, "successful_generations": 0, "failed_attempts": 0,
                       "output_tokens": 0, "input_tokens": 0, "wall_time_s": 0.0},
            "by_run": {},
            "stops": [],
        }
        # keys added later; older ledgers (e.g. from the pilot) get them with zero values
        self.data["totals"].setdefault("interrupted_calls", 0)
        self.data["totals"].setdefault("interrupted_output_tokens_upper_bound", 0)
        self.data.setdefault("interruptions", [])
        self.data.setdefault("in_flight", None)
        self.data["caps"] = {"max_physical_generations": self.max_generations,    # the caps in force now
                             "max_physical_output_tokens": self.max_output_tokens}
        self._settle_interrupted()

    def _settle_interrupted(self) -> None:
        """A chunk that was started but never recorded (job killed mid-chunk) is charged at its
        upper bound: every request counts as a call and as max_new_tokens output tokens."""
        fl = self.data.get("in_flight")
        if not fl:
            return
        t = self.totals
        t["physical_calls"] += int(fl["n_requests"])
        t["interrupted_calls"] += int(fl["n_requests"])
        t["interrupted_output_tokens_upper_bound"] += int(fl["n_requests"]) * int(fl["max_new_tokens"])
        self.data["interruptions"].append({**fl, "settled": utc_now()})
        self.data["in_flight"] = None
        self.save()

    def begin_chunk(self, run_key: str, n_requests: int, max_new_tokens: int) -> None:
        self.data["in_flight"] = {"run": run_key, "n_requests": int(n_requests),
                                  "max_new_tokens": int(max_new_tokens), "started": utc_now()}
        self.save()

    @property
    def totals(self) -> dict:
        return self.data["totals"]

    def _peer_committed(self) -> tuple[int, int]:
        calls = tokens = 0
        for p in self.peers:
            d = read_json(p, default=None)
            if d:
                c, t = _committed(d)
                calls += c
                tokens += t
        return calls, tokens

    def remaining_generations(self) -> int:
        return max(0, self.max_generations - self.totals["physical_calls"] - self._peer_committed()[0])

    def remaining_output_tokens(self) -> int:
        spent = self.totals["output_tokens"] + self.totals.get("interrupted_output_tokens_upper_bound", 0)
        return max(0, self.max_output_tokens - spent - self._peer_committed()[1])

    def allowance(self, wanted: int, max_new_tokens: int) -> int:
        """Largest number of new requests that cannot breach either cap even if every
        request produced max_new_tokens tokens."""
        return max(0, min(int(wanted), self.remaining_generations(), self.remaining_output_tokens() // max_new_tokens))

    def record(self, run_key: str, calls: int, successes: int, failures: int, output_tokens: int,
               input_tokens: int, wall_time_s: float) -> None:
        t = self.totals
        t["physical_calls"] += calls
        t["successful_generations"] += successes
        t["failed_attempts"] += failures
        t["output_tokens"] += output_tokens
        t["input_tokens"] += input_tokens
        t["wall_time_s"] += wall_time_s
        r = self.data["by_run"].setdefault(run_key, {"physical_calls": 0, "successful_generations": 0,
                                                      "failed_attempts": 0, "output_tokens": 0,
                                                      "input_tokens": 0, "wall_time_s": 0.0})
        r["physical_calls"] += calls
        r["successful_generations"] += successes
        r["failed_attempts"] += failures
        r["output_tokens"] += output_tokens
        r["input_tokens"] += input_tokens
        r["wall_time_s"] += wall_time_s
        self.data["in_flight"] = None
        self.save()

    def mark_stop(self, run_key: str, reason: str) -> None:
        self.data["stops"].append({"time": utc_now(), "run": run_key, "reason": reason,
                                   "totals": dict(self.totals)})
        self.save()

    def save(self) -> None:
        write_json(self.path, self.data)
