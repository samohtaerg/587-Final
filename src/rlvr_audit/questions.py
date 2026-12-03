"""Question pools drawn from the frozen reasoning-gym Countdown generator.

reasoning-gym's CountdownDataset seeds item ``idx`` with ``Random(dataset_seed + idx)``.
Each pool therefore owns the seed interval [base, base + size) with
``base = master_seed + seed_block * SEED_BLOCK_SIZE``; intervals of different pools
are checked to be disjoint (changing only the pool name would NOT be enough).
"""
from __future__ import annotations

import dataclasses
import importlib.metadata
import json
from collections import Counter, defaultdict
from pathlib import Path

from .common import ConfigError, read_jsonl, sha256_file, sha256_obj, sha256_text, task_config_hash, write_jsonl
from .prompting import render_prompt
from .verifier import check_generator_solution

SEED_BLOCK_SIZE = 1_000_000
TASK_KEYS = ("min_numbers", "max_numbers", "min_value", "max_value", "min_target", "max_target",
             "operators", "shuffle")


def _countdown_module():
    import reasoning_gym.games.countdown as countdown  # imported lazily (sympy is slow to import)
    return countdown


def generator_info() -> dict:
    mod = _countdown_module()
    info = {
        "generator": "reasoning_gym.games.countdown.CountdownDataset",
        "reasoning_gym_version": importlib.metadata.version("reasoning-gym"),
        "countdown_source_sha256": sha256_file(mod.__file__),
        "config_fields": sorted(f.name for f in dataclasses.fields(mod.CountdownConfig)),
        "seed_scheme": "random.Random(dataset_seed + idx)",
        "install_source": None,
    }
    try:
        dist = importlib.metadata.distribution("reasoning-gym")
        direct = dist.read_text("direct_url.json")
        if direct:
            info["install_source"] = json.loads(direct)  # contains the git commit if installed from git
    except Exception:  # noqa: BLE001 - informational only
        pass
    return info


def rg_config(task_cfg: dict, dataset_seed: int, size: int):
    mod = _countdown_module()
    fields = {f.name for f in dataclasses.fields(mod.CountdownConfig)}
    unknown = [k for k in TASK_KEYS if k in task_cfg and k not in fields]
    if unknown:
        raise ConfigError(f"reasoning-gym CountdownConfig no longer has fields {unknown}; adapt and record")
    kwargs = {k: task_cfg[k] for k in TASK_KEYS if k in task_cfg}
    kwargs["operators"] = tuple(kwargs.get("operators", ("+", "-", "*", "/")))
    cfg = mod.CountdownConfig(seed=dataset_seed, size=size, **kwargs)
    cfg.validate()
    return cfg


def pool_seed_interval(cfg: dict, pool: str, size: int | None = None) -> tuple[int, int]:
    pcfg = cfg["pools"][pool]
    n = int(size if size is not None else pcfg["questions"])
    if n > SEED_BLOCK_SIZE:
        raise ConfigError(f"pool {pool} larger than a seed block")
    base = int(cfg["experiment"]["master_seed"]) + int(pcfg["seed_block"]) * SEED_BLOCK_SIZE
    return base, base + n


def check_seed_intervals(cfg: dict) -> dict:
    intervals = {p: pool_seed_interval(cfg, p) for p in cfg["pools"]}
    blocks = Counter(int(v["seed_block"]) for v in cfg["pools"].values())
    overlaps = []
    names = sorted(intervals)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            (a0, a1), (b0, b1) = intervals[a], intervals[b]
            if a0 < b1 and b0 < a1:
                overlaps.append((a, b))
    return {
        "intervals": {k: list(v) for k, v in intervals.items()},
        "duplicate_seed_blocks": [b for b, c in blocks.items() if c > 1],
        "overlapping_pools": overlaps,
        "ok": not overlaps and all(c == 1 for c in blocks.values()),
    }


def generate_pool(cfg: dict, pool: str, n_questions: int | None = None) -> list[dict]:
    """Deterministically generate a pool. Raises if any generator solution cannot be
    expressed in the strict verifier grammar (the generation rule must then be fixed
    before the pilot; questions are never dropped silently)."""
    check = check_seed_intervals(cfg)
    if not check["ok"]:
        raise ConfigError(f"question seed intervals overlap: {check}")
    n = int(n_questions if n_questions is not None else cfg["pools"][pool]["questions"])
    base, _ = pool_seed_interval(cfg, pool, n)
    mod = _countdown_module()
    dataset = mod.CountdownDataset(rg_config(cfg["task"], base, n))
    template = cfg["prompt"]["template"]
    tch = task_config_hash(cfg)
    rows, failures = [], []
    for idx in range(n):
        item = dataset[idx]
        md = item["metadata"]
        numbers = [int(x) for x in md["numbers"]]
        target = int(md["target"])
        solution_check = check_generator_solution(item["answer"], numbers, target)
        if not solution_check["witness_ok"]:
            failures.append({"idx": idx, "answer": item["answer"], "check": solution_check})
        prompt_text = render_prompt(template, numbers, target)
        rows.append({
            "pool": pool,
            "record_id": f"{pool}-{idx:05d}",
            "index": idx,
            "rg_dataset_seed": base,
            "rg_effective_seed": base + idx,
            "numbers": numbers,
            "target": target,
            "generator_solution": item["answer"],
            "generator_metadata": json.loads(json.dumps(md, default=list)),
            "solution_check": solution_check,
            "question_hash": sha256_obj({"numbers_multiset": sorted(numbers), "target": target}),
            "prompt_text": prompt_text,
            "prompt_hash": sha256_text(prompt_text),
            "task_config_hash": tch,
        })
    if failures:
        raise ConfigError(f"{len(failures)} generator solutions are not valid under the strict verifier "
                          f"grammar (first: {failures[0]}); fix the generation rule before piloting")
    return rows


def duplicate_report(rows: list[dict]) -> dict:
    """Identical prompts / question multisets across independently drawn records.
    They are kept (iid sampling can repeat questions) and only reported."""
    by_prompt, by_question = defaultdict(list), defaultdict(list)
    for r in rows:
        by_prompt[r["prompt_hash"]].append(r["record_id"])
        by_question[r["question_hash"]].append(r["record_id"])
    return {
        "duplicate_prompt_groups": [v for v in by_prompt.values() if len(v) > 1],
        "duplicate_question_groups": [v for v in by_question.values() if len(v) > 1],
    }


def save_pool(path: Path, rows: list[dict]) -> str:
    write_jsonl(path, rows)
    return sha256_file(path)


def load_pool(path: Path) -> list[dict]:
    rows = read_jsonl(path, tolerate_torn_tail=False)
    if not rows:
        raise FileNotFoundError(f"no questions at {path}")
    return rows
