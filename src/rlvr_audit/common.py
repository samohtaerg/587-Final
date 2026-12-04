"""Shared helpers: hashing, stable seeds, JSON/YAML I/O, config and artifact paths."""
from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import yaml

PACKAGE_VERSION = "0.1.0"


# ----------------------------------------------------------------------------- hashing
def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_obj(obj: Any) -> str:
    return sha256_text(canonical_json(obj))


def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def stable_int(*parts: Any, bits: int = 31) -> int:
    """Process-independent integer seed (Python's hash() is salted per process)."""
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % ((1 << bits) - 1)


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# ----------------------------------------------------------------------------- I/O
def load_yaml(path: str | os.PathLike) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def dump_yaml(obj: Any, path: str | os.PathLike) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(obj, f, sort_keys=False, allow_unicode=True, width=100)
    os.replace(tmp, path)


def write_json(path: str | os.PathLike, obj: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_json(path: str | os.PathLike, default: Any = None) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_jsonl(path: str | os.PathLike, rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, path)


def read_jsonl(path: str | os.PathLike, tolerate_torn_tail: bool = True) -> list[dict]:
    """Read JSONL. A crash can leave a half-written last line; it is skipped (the
    request is then simply not complete and will be re-issued with the same seed)."""
    path = Path(path)
    if not path.exists():
        return []
    rows: list[dict] = []
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            if tolerate_torn_tail and i == len(lines) - 1:
                continue
            raise
    return rows


# ----------------------------------------------------------------------------- config
class ConfigError(RuntimeError):
    pass


def load_config(path: str | os.PathLike) -> dict:
    cfg = load_yaml(path)
    for key in ("experiment", "models", "task", "prompt", "generation", "engine", "verifier",
                "pools", "replay", "multiscale", "control", "paths"):
        if key not in cfg:
            raise ConfigError(f"config {path} is missing section '{key}'")
    return cfg


def config_hash(cfg: dict) -> str:
    """Hash of everything except the `freeze` bookkeeping block."""
    body = {k: v for k, v in cfg.items() if k != "freeze"}
    return sha256_obj(body)


def task_config_hash(cfg: dict) -> str:
    return sha256_obj({"task": cfg["task"], "prompt": cfg["prompt"]})


def deep_update(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_update(out[k], v)
        else:
            out[k] = v
    return out


def experiment_id(cfg: dict) -> str:
    return str(cfg["experiment"]["name"])


def decode_config(cfg: dict) -> dict:
    """Backend-agnostic decode settings that must be identical for both models."""
    g = cfg["generation"]
    return {
        "temperature": g["temperature"],
        "top_p": g["top_p"],
        "top_k": g["top_k"],
        "min_p": g.get("min_p", 0.0),
        "repetition_penalty": g.get("repetition_penalty", 1.0),
        "frequency_penalty": g.get("frequency_penalty", 0.0),
        "presence_penalty": g.get("presence_penalty", 0.0),
        "max_new_tokens": g.get("max_new_tokens") or g["max_new_tokens_initial"],
        "samples_per_request": g.get("samples_per_request", 1),
        "stop_strings": list(g.get("stop_strings") or []),
        "stop_token_strings": list(g.get("stop_token_strings") or []),
        "skip_special_tokens": bool(g.get("skip_special_tokens", True)),
        "do_sample": True,
    }


def decode_config_hash(cfg: dict) -> str:
    return sha256_obj(decode_config(cfg))


class Paths:
    """All artifact locations derive from `paths.artifacts` (relative to the CWD)."""

    def __init__(self, cfg: dict, root: str | os.PathLike | None = None):
        base = Path(cfg["paths"]["artifacts"])
        if not base.is_absolute():
            base = Path(root or os.getcwd()) / base
        self.root = base
        self.generations = base / "generations"
        self.questions_dir = base / "questions"
        self.figures = base / "figures"
        self.pilot = base / "pilot"
        self.preflight = base / "preflight"

    def ensure(self) -> "Paths":
        for p in (self.root, self.generations, self.questions_dir, self.figures, self.pilot, self.preflight):
            p.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def manifest(self) -> Path:
        return self.root / "manifest.json"

    @property
    def questions_all(self) -> Path:
        return self.root / "questions.jsonl"

    def questions_pool(self, pool: str) -> Path:
        return self.questions_dir / f"{pool}.jsonl"

    def generations_file(self, pool: str, role: str) -> Path:
        return self.generations / pool / f"{role}.jsonl"

    @property
    def costs(self) -> Path:
        return self.root / "physical_costs.json"

    @property
    def scores(self) -> Path:
        return self.root / "scores.parquet"

    def scores_versioned(self, version: str) -> Path:
        return self.root / f"scores_{version}.parquet"

    @property
    def reference_summary(self) -> Path:
        return self.root / "reference_summary.json"

    @property
    def replay_results(self) -> Path:
        return self.root / "replay_results.parquet"

    @property
    def replay_consumption(self) -> Path:
        return self.root / "replay_consumption.parquet"

    @property
    def control_results(self) -> Path:
        return self.root / "control_results.parquet"

    @property
    def failure_modes(self) -> Path:
        return self.root / "failure_modes.json"

    @property
    def failure_modes_md(self) -> Path:
        return self.root / "failure_modes.md"

    @property
    def failure_examples_md(self) -> Path:
        return self.root / "failure_examples.md"

    @property
    def report(self) -> Path:
        return self.root / "report.md"
