"""Score raw generations with the versioned verifier. Raw records are never modified."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .cache import GenerationStore
from .common import Paths
from .questions import load_pool
from .verifier import SUPPORTED_VERSIONS, verify

SCORE_COLUMNS = ["request_id", "cache_key", "experiment_id", "pool", "record_id", "model_role", "model_id",
                 "model_revision", "rollout_index", "seed", "backend", "status", "retry_count", "input_tokens",
                 "output_tokens", "finish_reason", "truncated", "verifier_version", "correct", "failure_reason",
                 "failure_detail", "extracted_expression"]


def _questions_for(paths: Paths, pool: str, cache: dict) -> dict:
    if pool not in cache:
        cache[pool] = {q["record_id"]: q for q in load_pool(paths.questions_pool(pool))}
    return cache[pool]


def score_all(cfg: dict, paths: Paths, log=print) -> pd.DataFrame:
    version = cfg["verifier"]["version"]
    if version not in SUPPORTED_VERSIONS:
        raise RuntimeError(f"config asks for verifier {version}; this code implements {SUPPORTED_VERSIONS}")
    allow_unary = bool(cfg["verifier"].get("allow_unary_minus", False))
    out_path = paths.scores_versioned(version)
    prev = pd.read_parquet(out_path) if out_path.exists() else pd.DataFrame(columns=SCORE_COLUMNS)
    prev_keys = set(zip(prev["request_id"], prev["cache_key"], prev["status"])) if len(prev) else set()
    qcache: dict = {}
    new_rows = []
    files = sorted(Path(paths.generations).glob("*/*.jsonl"))
    for f in files:
        for rid, rec in GenerationStore(f).latest().items():
            if (rid, rec["cache_key"], rec["status"]) in prev_keys:
                continue  # already scored with this verifier version
            q = _questions_for(paths, rec["pool"], qcache)[rec["record_id"]]
            row = {k: rec.get(k) for k in SCORE_COLUMNS if k in rec}
            row["verifier_version"] = version
            if rec["status"] == "ok":
                res = verify(rec["raw_output"], q["numbers"], q["target"], bool(rec["truncated"]), allow_unary,
                             version=version)
                row.update(correct=float(res.correct), failure_reason=res.failure_reason,
                           failure_detail=res.failure_detail, extracted_expression=res.extracted_expression)
            else:  # a failed request is missing data, never a wrong answer
                row.update(correct=None, failure_reason=None, failure_detail="request_failed",
                           extracted_expression=None)
            new_rows.append(row)
    new = pd.DataFrame(new_rows, columns=SCORE_COLUMNS)
    if len(prev):
        # a request that failed before and now succeeded replaces its 'failed' row
        prev = prev[~prev["request_id"].isin(set(new["request_id"]))]
    scores = pd.concat([prev, new], ignore_index=True) if len(prev) else new
    scores["correct"] = scores["correct"].astype("float64")
    dup = scores.duplicated("request_id")
    if dup.any():
        raise RuntimeError(f"{int(dup.sum())} request ids scored twice")
    scores = scores.sort_values(["pool", "model_role", "record_id", "rollout_index"]).reset_index(drop=True)
    scores.to_parquet(out_path, index=False)
    scores.to_parquet(paths.scores, index=False)
    log(f"scored {len(new)} new records; {len(scores)} total with verifier {version} -> {paths.scores}")
    return scores
