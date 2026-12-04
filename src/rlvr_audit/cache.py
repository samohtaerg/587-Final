"""Durable generation store (append-only JSONL) and the physical cost ledger."""
from __future__ import annotations

import json
import os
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


class CostLedger:
    """Physical costs of every LLM call made by this project (pilot, formal, retries).
    Cache hits cost nothing; failed attempts count as calls."""

    def __init__(self, path: Path, max_generations: int, max_output_tokens: int):
        self.path = Path(path)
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

    def remaining_generations(self) -> int:
        return max(0, self.max_generations - self.totals["physical_calls"])

    def remaining_output_tokens(self) -> int:
        spent = self.totals["output_tokens"] + self.totals.get("interrupted_output_tokens_upper_bound", 0)
        return max(0, self.max_output_tokens - spent)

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
