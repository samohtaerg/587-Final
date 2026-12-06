"""Command-line entry point.

Main path:   preflight -> pilot -> freeze -> collect -> score -> analyze-reference -> replay
             -> failure-modes -> report
Diagnostics: compare-verifiers, pilot-diagnose (before the freeze), collect-status
Packaging:   export-results (results without raw outputs), handoff (code + results in one zip)
`preflight` runs no inference."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
import os
import platform
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from . import questions as Q
from .allocation import design_allocations
from .cache import CostLedger, GenerationStore, dir_lock, lane_ledger_paths
from .common import (PACKAGE_VERSION, ConfigError, Paths, config_hash, decode_config, decode_config_hash,
                     dump_yaml, load_config, read_json, sha256_file, sha256_obj, task_config_hash, utc_now,
                     write_json)
from .generation import collect, make_backend, resolve_model_specs
from .prompting import input_hash, serialize_input
from .replay import IncompleteBankError, RolloutBank, analyze_full_bank, control_bank, run_replays
from .scoring import score_all
from .tail_bounds import beta_bound, best_case_resolution
from .verifier import SUPPORTED_VERSIONS

EXIT_BUDGET = 3
EXIT_TIME = 4        # this job's time budget is used up; more work remains (submit the next job)
MIN_MINUTES_TO_START_MODEL = 5
PILOT_POOLS = ("pilot", "pilot_r2", "pilot_r3")


def _log(msg: str) -> None:
    print(msg, flush=True)


def _lane_ledger_path(paths: Paths, lane: str) -> Path:
    return paths.costs.with_name(f"{paths.costs.stem}_{lane}{paths.costs.suffix}")


def _ledger(cfg: dict, paths: Paths, lane: str | None = None) -> CostLedger:
    """The main ledger, or a lane's own ledger. Either way the caps apply to all ledgers together."""
    e = cfg["experiment"]
    own = _lane_ledger_path(paths, lane) if lane else paths.costs
    peers = [paths.costs, *lane_ledger_paths(paths.costs)]
    return CostLedger(own, e["max_physical_generations"], e["max_physical_output_tokens"], peers=peers)


FORMAL_LANES = [(pool, role) for pool in ("audit", "reference") for role in ("base", "rlvr")]


def _collection_progress(cfg: dict, paths: Paths) -> dict:
    out = {}
    for pool, role in FORMAL_LANES:
        need = int(cfg["pools"][pool]["questions"]) * int(cfg["pools"][pool]["depth_per_model"])
        done = sum(1 for r in GenerationStore(paths.generations_file(pool, role)).latest().values()
                   if r.get("status") == "ok")
        out[f"{pool}-{role}"] = {"done": done, "needed": need, "complete": done >= need}
    return out


def _witness_map(cfg: dict, rows: list[dict]) -> dict:
    return {input_hash(serialize_input(q["prompt_text"], cfg["prompt"]["format"])):
            q["solution_check"]["witness_expression"] for q in rows}


def _pkg_versions() -> dict:
    out = {}
    for name in ("numpy", "scipy", "pandas", "pyarrow", "matplotlib", "reasoning-gym", "huggingface_hub",
                 "torch", "vllm", "transformers", "accelerate", "sympy"):
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None
    return out


def _code_version() -> dict:
    info = {"package_version": PACKAGE_VERSION, "git_commit": None, "git_dirty": None}
    try:
        root = Path(__file__).resolve().parents[2]
        info["git_commit"] = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                                            text=True, timeout=10).stdout.strip() or None
        dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True,
                               timeout=10).stdout
        info["git_dirty"] = bool(dirty.strip()) if info["git_commit"] else None
    except Exception:  # noqa: BLE001
        pass
    return info


def _gpu_summary() -> dict:
    try:
        import torch
        if torch.cuda.is_available():
            return {"available": True, "count": torch.cuda.device_count(),
                    "names": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],
                    "memory_gb": [round(torch.cuda.get_device_properties(i).total_memory / 2**30, 1)
                                  for i in range(torch.cuda.device_count())], "source": "torch"}
    except Exception:  # noqa: BLE001
        pass
    if shutil.which("nvidia-smi"):
        try:
            res = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=20)
            names = [l.strip() for l in res.stdout.splitlines() if l.strip()]
            return {"available": bool(names), "count": len(names), "names": names, "source": "nvidia-smi"}
        except Exception:  # noqa: BLE001
            pass
    return {"available": False, "count": 0, "names": [], "source": None}


# ============================================================================ preflight
DEFAULT_README_KEYWORDS = ("Qwen3-4B-Base", "GRPO", "DAPO-Math-17k", "DAPO")


def _hub_model_check(model_id: str, readme_keywords=DEFAULT_README_KEYWORDS) -> dict:
    out = {"model_id": model_id, "reachable": False}
    try:
        from huggingface_hub import HfApi, hf_hub_download
        info = HfApi().model_info(model_id, files_metadata=True)
        out.update(reachable=True, sha=info.sha, gated=getattr(info, "gated", None),
                   card_base_model=(info.card_data or {}).get("base_model") if info.card_data else None,
                   tags=list(info.tags or []))
        tok_files = {}
        for s in info.siblings or []:
            if s.rfilename in ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt",
                               "special_tokens_map.json", "added_tokens.json", "generation_config.json"):
                tok_files[s.rfilename] = getattr(s, "blob_id", None) or (s.lfs or {}).get("sha256")
        out["tokenizer_file_blobs"] = tok_files
        try:
            gc_path = hf_hub_download(model_id, "generation_config.json", revision=info.sha)
            out["generation_config"] = json.loads(Path(gc_path).read_text())
        except Exception as exc:  # noqa: BLE001
            out["generation_config_error"] = repr(exc)
        try:
            readme = Path(hf_hub_download(model_id, "README.md", revision=info.sha)).read_text(errors="replace")
            out["readme_mentions"] = {k: (k.lower() in readme.lower()) for k in readme_keywords}
        except Exception as exc:  # noqa: BLE001
            out["readme_error"] = repr(exc)
    except Exception as exc:  # noqa: BLE001
        out["error"] = repr(exc)
    return out


def cmd_preflight(args) -> int:
    cfg = load_config(args.config)
    paths = Paths(cfg).ensure()
    rep: dict = {"time": utc_now(), "config": str(args.config), "config_hash": config_hash(cfg), "blockers": [],
                 "warnings": []}
    rep["environment"] = {"python": platform.python_version(), "platform": platform.platform(),
                          "packages": _pkg_versions(), "gpu": _gpu_summary(), "code": _code_version()}
    hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    disk = {}
    for label, p in (("artifacts", paths.root), ("hf_cache", hf_home)):
        q = p
        while not q.exists():
            q = q.parent
        du = shutil.disk_usage(q)
        disk[label] = {"path": str(p), "free_gb": round(du.free / 2**30, 1)}
    rep["environment"]["disk"] = disk
    pk = rep["environment"]["packages"]
    if not rep["environment"]["gpu"]["available"]:
        rep["blockers"].append("no CUDA GPU visible: real inference cannot run here")
    if cfg["engine"]["backend"] == "vllm" and not pk.get("vllm"):
        rep["blockers"].append("engine.backend=vllm but vllm is not installed")
    if cfg["engine"]["backend"] == "transformers" and not (pk.get("transformers") and pk.get("torch")):
        rep["blockers"].append("engine.backend=transformers but torch/transformers are not installed")
    if disk["hf_cache"]["free_gb"] < 20:
        rep["blockers"].append(f"only {disk['hf_cache']['free_gb']} GB free for model weights (~16 GB needed)")

    # generator
    gi = Q.generator_info()
    rep["generator"] = gi
    missing = [k for k in Q.TASK_KEYS if k in cfg["task"] and k not in gi["config_fields"]]
    if missing:
        rep["blockers"].append(f"reasoning-gym CountdownConfig lacks fields {missing}")
    seeds = Q.check_seed_intervals(cfg)
    rep["question_seed_intervals"] = seeds
    if not seeds["ok"]:
        rep["blockers"].append("question seed intervals overlap")
    try:
        pilot_rows = Q.generate_pool(cfg, "pilot")
        rep["pilot_question_check"] = {"n": len(pilot_rows),
                                       "solutions_needing_unary_rewrite": sum(not r["solution_check"]["strict_ok"]
                                                                              for r in pilot_rows),
                                       "duplicates": Q.duplicate_report(pilot_rows)}
    except Exception as exc:  # noqa: BLE001
        rep["blockers"].append(f"pilot question generation failed: {exc!r}")

    # models (no weights are downloaded here)
    kw = cfg["models"]["rlvr"].get("readme_keywords") or DEFAULT_README_KEYWORDS
    models = {role: _hub_model_check(cfg["models"][role]["model_id"], kw) for role in ("base", "rlvr")}
    rep["models"] = models
    for role, m in models.items():
        if not m["reachable"]:
            rep["blockers"].append(f"cannot reach the Hub for {m['model_id']} ({m.get('error', '')[:160]})")
    if models["rlvr"].get("reachable"):
        claimed = cfg["models"]["rlvr"].get("claimed_base_model")
        cb = models["rlvr"].get("card_base_model")
        cb_list = cb if isinstance(cb, list) else [cb]
        rep["lineage"] = {"claimed_base": claimed, "card_base_model": cb,
                          "card_matches_claim": claimed in cb_list,
                          "readme_mentions": models["rlvr"].get("readme_mentions")}
        if claimed not in cb_list:
            rep["warnings"].append("model card base_model does not list the claimed base; check lineage by hand")
    if all(m.get("reachable") for m in models.values()):
        a, b = models["base"]["tokenizer_file_blobs"], models["rlvr"]["tokenizer_file_blobs"]
        keys = sorted((set(a) | set(b)) - {"generation_config.json"})
        same = {k: (a.get(k) == b.get(k)) for k in keys}
        rep["tokenizers"] = {"files_identical": same, "all_identical": all(same.values())}
        if not all(same.values()):
            rep["warnings"].append("tokenizer files differ between the two repos; inputs are still the same "
                                   "string, token ids are compared during collection")
        stops = set(cfg["generation"]["stop_token_strings"])
        rep["generation_config_eos"] = {r: (models[r].get("generation_config") or {}).get("eos_token_id")
                                        for r in models}
        rep["note_stop_rules"] = (f"shared stop token strings {sorted(stops)} are resolved per tokenizer at load "
                                  "time and must map to identical ids; HF generation_config defaults are ignored.")
        probe = _tokenizer_probe(cfg, models)
        rep["tokenizer_probe"] = probe
        if "error" in probe:
            rep["warnings"].append(f"tokenizer probe failed ({probe['error'][:160]}); the same checks run at model load")
        else:
            rep["blockers"] += probe["problems"]

    # budgets (deterministic)
    pools = cfg["pools"]
    formal = {p: pools[p]["questions"] * pools[p]["depth_per_model"] * 2 for p in ("audit", "reference")}
    pilot_gen = pools["pilot"]["questions"] * pools["pilot"]["depth_per_model"] * 2
    total = sum(formal.values()) + pilot_gen
    e = cfg["experiment"]
    est = cfg.get("estimates", {})
    mean_tok = float(est.get("assumed_mean_output_tokens", 1200))
    tps = float(est.get("assumed_output_tokens_per_second", 2000))
    max_new = int(cfg["generation"]["max_new_tokens_initial"])
    rep["budget"] = {
        "generations_by_pool": {**formal, "pilot": pilot_gen}, "total_planned_generations": total,
        "cap_generations": e["max_physical_generations"], "cap_output_tokens": e["max_physical_output_tokens"],
        "max_mean_output_tokens_within_token_cap": e["max_physical_output_tokens"] / total,
        "assumed_mean_output_tokens": mean_tok,
        "projected_output_tokens_at_assumption": total * mean_tok,
        "worst_case_output_tokens_at_max_new_tokens": total * max_new,
        "projected_generation_wall_hours_at_assumption": total * mean_tok / tps / 3600,
        "assumed_output_tokens_per_second": tps,
        "projected_raw_output_disk_mb": total * mean_tok * float(est.get("assumed_bytes_per_output_token", 4.5)) / 2**20,
        "model_weights_disk_gb_approx": 16,
        "note": "assumptions are placeholders until the pilot measures real lengths and throughput",
    }
    if total > e["max_physical_generations"]:
        rep["blockers"].append("planned generations exceed the physical generation cap")
    if total * mean_tok > e["max_physical_output_tokens"]:
        rep["warnings"].append("at the assumed mean length the token cap would stop collection early")

    # design feasibility
    A, C = pools["audit"]["questions"], pools["audit"]["depth_per_model"]
    alpha = float(e["alpha"])
    feas = []
    for B in cfg["replay"]["budgets"]:
        for control in (False, True):
            for al in design_allocations(cfg, A, C // 2 if control else C, int(B), control=control):
                s = al.summary()
                row = {"budget": int(B), "control": control, "design": al.design, "feasible": al.feasible,
                       "infeasible_reason": al.infeasible_reason, "n_pairs": al.n_pairs,
                       "n_questions": al.n_questions, "budget_used": al.budget_used,
                       "unused_budget": al.unused_budget, "allocation_by_scale": s["allocation_by_scale"]}
                if al.feasible:
                    row["hoeffding_half_width"] = 4 * math.sqrt(math.log(2 / alpha) / (2 * al.n_pairs))
                    if al.design.startswith("multidepth"):
                        bc = best_case_resolution(cfg["multiscale"]["thresholds"], al.depths,
                                                  cfg["multiscale"]["h_grid"], alpha,
                                                  [sc["n_pairs"] for sc in s["allocation_by_scale"]])
                        row["tail_best_case"] = bc
                feas.append(row)
    rep["design_feasibility"] = feas
    beta_tab = {}
    for n in sorted(set(cfg["multiscale"]["depths_per_model"]) | set(cfg["control"]["multiscale_depths_per_model"])):
        beta_tab[str(n)] = {str(h): beta_bound(n, h) for h in cfg["multiscale"]["h_grid"]}
    rep["beta_table"] = beta_tab
    asym = best_case_resolution(cfg["multiscale"]["thresholds"], cfg["multiscale"]["depths_per_model"],
                                cfg["multiscale"]["h_grid"], alpha)
    eps_all = [e["epsilon_primary"]] + list(e["epsilon_sensitivity"])
    rep["tail_resolution_infinite_pairs"] = {
        **asym,
        "certified_small_reachable": {str(x): asym["min_possible_high"] <= x ** 2 / 4 for x in eps_all},
        "certified_substantial_reachable": {str(x): asym["max_possible_low"] >= x ** 2 for x in eps_all},
    }
    rep["ready_for_pilot"] = not rep["blockers"]
    write_json(paths.preflight / "preflight.json", rep)
    (paths.preflight / "preflight.md").write_text(_preflight_md(rep, cfg), encoding="utf-8")
    _log(_preflight_md(rep, cfg))
    return 0


def _preflight_md(rep: dict, cfg: dict) -> str:
    L = [f"# Preflight ({rep['time']})", "", f"READY FOR PILOT: **{'yes' if rep['ready_for_pilot'] else 'no'}**", ""]
    if rep["blockers"]:
        L += ["## Blockers", *[f"- {b}" for b in rep["blockers"]], ""]
    if rep["warnings"]:
        L += ["## Warnings", *[f"- {w}" for w in rep["warnings"]], ""]
    env = rep["environment"]
    L += ["## Environment", f"- python {env['python']} on {env['platform']}",
          f"- GPU: {env['gpu']}", f"- disk: {env['disk']}",
          "- packages: " + ", ".join(f"{k}={v}" for k, v in env["packages"].items()), ""]
    g = rep["generator"]
    L += ["## Generator", f"- reasoning-gym {g['reasoning_gym_version']}, countdown.py sha256 "
          f"{g['countdown_source_sha256'][:16]}..., seed scheme `{g['seed_scheme']}`",
          f"- seed intervals: {rep['question_seed_intervals']['intervals']} (disjoint: "
          f"{rep['question_seed_intervals']['ok']})", f"- pilot question check: {rep.get('pilot_question_check')}", ""]
    tp = rep.get("tokenizer_probe")
    if tp:
        L += ["## Tokenizer probe (both tokenizers, first pilot input)"]
        if "error" in tp:
            L.append(f"- probe failed: {tp['error'][:200]}")
        else:
            for role in ("base", "rlvr"):
                t = tp[role]
                L.append(f"- {role}: adds BOS={t['adds_bos_token']} (bos id {t['bos_token_id']}), eos id "
                         f"{t['eos_token_id']}, stop ids {t['stop_token_ids']}, input tokens {t['n_input_tokens']}, "
                         f"first ids {t['first_input_ids']}")
            same = tp["base"]["input_ids_sha256"] == tp["rlvr"]["input_ids_sha256"]
            L.append(f"- identical input token ids: {same}; output encode/decode check: {tp.get('decode_check')}")
            L.append(f"- problems: {tp['problems'] or 'none'}")
        L.append("")
    L += ["## Models"]
    for role, m in rep["models"].items():
        L.append(f"- {role}: {m['model_id']} reachable={m['reachable']} sha={m.get('sha')} "
                 f"card_base_model={m.get('card_base_model')} {('error=' + m['error'][:120]) if m.get('error') else ''}")
    if "lineage" in rep:
        L.append(f"- lineage: {rep['lineage']}")
    if "tokenizers" in rep:
        L.append(f"- tokenizers: {rep['tokenizers']}")
    b = rep["budget"]
    L += ["", "## Budget (deterministic; lengths are assumptions until the pilot)",
          f"- planned generations: {b['generations_by_pool']} -> total {b['total_planned_generations']} "
          f"(cap {b['cap_generations']})",
          f"- the token cap allows a mean of {b['max_mean_output_tokens_within_token_cap']:.0f} output tokens "
          f"per generation; worst case at max_new_tokens: {b['worst_case_output_tokens_at_max_new_tokens']:,}",
          f"- at an assumed {b['assumed_mean_output_tokens']:.0f} tokens/generation: "
          f"{b['projected_output_tokens_at_assumption']:,.0f} tokens, "
          f"{b['projected_generation_wall_hours_at_assumption']:.1f} GPU-hours at "
          f"{b['assumed_output_tokens_per_second']:.0f} tok/s, {b['projected_raw_output_disk_mb']:.0f} MB raw text", ""]
    L += ["## Design feasibility per budget", "",
          "| budget | control | design | feasible | pairs | questions | used | unused | Hoeffding half-width | tail best-case [max W_L, min W_U] | reason |",
          "|---:|---|---|---|---:|---:|---:|---:|---:|---|---|"]
    for r in rep["design_feasibility"]:
        hw = f"{r['hoeffding_half_width']:.3f}" if r.get("hoeffding_half_width") is not None else ""
        tb = r.get("tail_best_case")
        tbs = f"[{tb['max_possible_low']:.3f}, {tb['min_possible_high']:.3f}]" if tb else ""
        L.append(f"| {r['budget']} | {r['control']} | {r['design']} | {r['feasible']} | {r['n_pairs']} | "
                 f"{r['n_questions']} | {r['budget_used']} | {r['unused_budget']} | {hw} | {tbs} | "
                 f"{r['infeasible_reason'] or ''} |")
    eps = cfg["experiment"]["epsilon_primary"]
    L += ["", f"Thresholds at epsilon={eps}: small if W <= {eps**2/4:g}, substantial if W >= {eps**2:g}.",
          "", "## beta_j(h) = min(1, 2 exp(-n h^2 / 2))", "",
          "| n \\ h | " + " | ".join(str(h) for h in cfg["multiscale"]["h_grid"]) + " |",
          "|---|" + "---:|" * len(cfg["multiscale"]["h_grid"])]
    for n, row in rep["beta_table"].items():
        L.append(f"| {n} | " + " | ".join(f"{v:.3g}" for v in row.values()) + " |")
    t = rep["tail_resolution_infinite_pairs"]
    L += ["", "## Tail interval resolution limit (main depths, infinitely many pairs)",
          f"- smallest attainable upper end W_U: {t['min_possible_high']:.4f}; largest attainable lower end W_L: "
          f"{t['max_possible_low']:.4f}",
          f"- certified_small reachable at all: {t['certified_small_reachable']}",
          f"- certified_substantial reachable at all: {t['certified_substantial_reachable']}",
          "- If a label is unreachable, that is a property of the pre-registered depths and h-grid, known before "
          "any generation; extra compute would not change it."]
    return "\n".join(L) + "\n"


# ============================================================================ pilot
def _pilot_pool_name(round_: int) -> str:
    return {1: "pilot", 2: "pilot_r2", 3: "pilot_r3"}[round_]


def _pilot_specs(cfg: dict, paths: Paths) -> dict:
    f = paths.pilot / "model_specs.json"
    specs = read_json(f)
    if specs is None:
        resolved = resolve_model_specs(cfg)
        write_json(f, resolved)
        return resolved
    for role in ("base", "rlvr"):
        if cfg["models"][role].get("revision") and specs[role]["revision"] != cfg["models"][role]["revision"]:
            raise ConfigError("model revision changed between pilot rounds")
    return specs  # keep the SHAs pinned at the first pilot round


def _summarize_scores(df: pd.DataFrame, wall: dict) -> dict:
    out = {}
    for role, sub in df.groupby("model_role"):
        ok = sub[sub["status"] == "ok"]
        toks = ok["output_tokens"].astype(float)
        out[role] = {
            "n_requests": int(len(sub)), "n_ok": int(len(ok)), "n_failed_requests": int((sub["status"] != "ok").sum()),
            "accuracy": float(ok["correct"].mean()) if len(ok) else None,
            "truncation_rate": float(ok["truncated"].astype(bool).mean()) if len(ok) else None,
            "failure_reasons": {k: int(v) for k, v in Counter(ok["failure_reason"].fillna("correct")).items()},
            "output_tokens": {"mean": float(toks.mean()), "median": float(toks.median()),
                              "p90": float(toks.quantile(0.9)), "p99": float(toks.quantile(0.99)),
                              "max": float(toks.max())} if len(ok) else None,
            "per_question_accuracy": ok.groupby("record_id")["correct"].mean().round(3).to_dict(),
            "wall_time_s": wall.get(role),
        }
    return out


def _pilot_recommendation(summary: dict, max_new: int, cands: list[int]) -> str:
    tr = {r: s["truncation_rate"] or 0.0 for r, s in summary.items()}
    p99 = {r: (s["output_tokens"] or {}).get("p99", 0) for r, s in summary.items()}
    acc = {r: s["accuracy"] for r, s in summary.items()}
    msgs = []
    if any(v > 0.05 for v in tr.values()):
        bigger = [c for c in cands if c > max_new]
        msgs.append(f"truncation above 5% ({tr}); test {bigger[:1] or 'a larger cap'} on new pilot "
                    "questions (pilot --round 2 --max-new-tokens ...).")
    elif all(v < 0.5 * min(c for c in cands) for v in p99.values()) and min(cands) < max_new:
        msgs.append(f"p99 output length {p99} is far below {min(cands)}; {min(cands)} would also be acceptable.")
    else:
        msgs.append(f"max_new_tokens={max_new} looks adequate (truncation {tr}).")
    if all(a is not None and a < 0.05 for a in acc.values()) or all(a is not None and a > 0.95 for a in acc.values()):
        msgs.append(f"accuracies {acc} are at a floor/ceiling; ONE task-difficulty change is allowed "
                    "(edit the task block, then pilot --round 3).")
    return " ".join(msgs)


def _review_md(df: pd.DataFrame, gens: dict, qmap: dict, n_min: int = 10) -> str:
    lines = ["# Pilot output review", "",
             "Read every sample below and confirm the verifier verdicts before running `freeze --reviewed`.", ""]
    picked = []
    for (role, reason), sub in df[df["status"] == "ok"].fillna({"failure_reason": "CORRECT"}).groupby(
            ["model_role", "failure_reason"]):
        picked += list(sub.sort_values("request_id")["request_id"][:2])
    if len(picked) < n_min:
        extra = df[(df["status"] == "ok") & ~df["request_id"].isin(picked)].sort_values("request_id")
        picked += list(extra["request_id"][: n_min - len(picked)])
    for rid in picked:
        rec = gens[rid]
        row = df[df["request_id"] == rid].iloc[0]
        q = qmap[rec["record_id"]]
        text = rec["raw_output"] or ""
        shown = text if len(text) <= 2500 else "[... " + str(len(text) - 2500) + " chars omitted ...]\n" + text[-2500:]
        lines += [f"## {rid}", f"- numbers {q['numbers']} target {q['target']} (generator witness: "
                  f"`{q['solution_check']['witness_expression']}`)",
                  f"- verdict: correct={row['correct']} reason={row['failure_reason']} detail={row['failure_detail']}",
                  f"- finish_reason={rec['finish_reason']} output_tokens={rec['output_tokens']}",
                  "", "```text", shown.replace("```", "'''"), "```", ""]
    return "\n".join(lines)


def _tokenizer_probe(cfg: dict, models: dict) -> dict:
    """Load both tokenizers (no weights) and check, before any GPU job: the shared stop strings map to
    the same single-token ids, EOS is among them, BOS handling fits the prompt format, and the first
    pilot input encodes to identical token ids under both tokenizers."""
    from .prompting import add_special_tokens, bos_problem, input_ids_problem
    try:
        from transformers import AutoTokenizer
        q = Q.generate_pool(cfg, "pilot", 1)[0]
        fmt = cfg["prompt"]["format"]
        text = serialize_input(q["prompt_text"], fmt)
        special = add_special_tokens(cfg)
        # a typical ending, decoded back with both tokenizers (detokenization must agree too)
        sample = ("Try 25 + 75 = 100, then 100 * 2 = 200.\n</think>\n\n**Final Answer**\n\\[\n"
                  "\\boxed{(25 + 75) \\times 2}\n\\]")
        out, problems, toks = {}, [], {}
        for role in ("base", "rlvr"):
            m = models[role]
            tok = AutoTokenizer.from_pretrained(m["model_id"], revision=m.get("sha"))
            toks[role] = tok
            ids = list(tok.encode(text, add_special_tokens=special))
            bos = tok.bos_token_id
            stop = {}
            for st in cfg["generation"]["stop_token_strings"]:
                tid = tok.convert_tokens_to_ids(st)
                stop[st] = None if tid is None or (tok.unk_token_id is not None and tid == tok.unk_token_id) else int(tid)
            probe_ids = list(tok.encode("probe", add_special_tokens=special))
            adds_bos = bool(probe_ids) and bos is not None and probe_ids[0] == bos
            out[role] = {"bos_token_id": bos, "eos_token_id": tok.eos_token_id, "adds_bos_token": adds_bos,
                         "add_special_tokens": special,
                         "stop_token_ids": stop, "n_input_tokens": len(ids), "input_ids_sha256": sha256_obj(ids),
                         "first_input_ids": ids[:8]}
            if any(v is None for v in stop.values()):
                problems.append(f"{role}: stop strings that are not single tokens: "
                                f"{[k for k, v in stop.items() if v is None]}")
            if tok.eos_token_id is not None and tok.eos_token_id not in stop.values():
                problems.append(f"{role}: EOS id {tok.eos_token_id} is not among the stop ids {stop}")
            p = bos_problem(fmt, adds_bos) or input_ids_problem(fmt, ids, bos)
            if p:
                problems.append(f"{role}: {p}")
        if out["base"]["stop_token_ids"] != out["rlvr"]["stop_token_ids"]:
            problems.append("the stop strings map to different ids in the two tokenizers")
        if out["base"]["input_ids_sha256"] != out["rlvr"]["input_ids_sha256"]:
            problems.append("the same input string encodes to different token ids in the two tokenizers")
        sample_ids = list(toks["base"].encode(sample, add_special_tokens=False))
        dec = {r: toks[r].decode(sample_ids, skip_special_tokens=bool(cfg["generation"].get("skip_special_tokens", True)))
               for r in ("base", "rlvr")}
        out["decode_check"] = {"same_ids": sample_ids == list(toks["rlvr"].encode(sample, add_special_tokens=False)),
                               "same_text": dec["base"] == dec["rlvr"], "round_trip": dec["base"] == sample}
        if not (out["decode_check"]["same_ids"] and out["decode_check"]["same_text"]):
            problems.append(f"the two tokenizers encode or decode model output differently: {out['decode_check']}")
        out["problems"] = problems
        return out
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)}


def cmd_pilot(args) -> int:
    cfg = load_config(args.config)
    paths = Paths(cfg).ensure()
    pool = _pilot_pool_name(args.round)
    if args.max_new_tokens:
        if args.max_new_tokens not in cfg["generation"]["max_new_tokens_candidates"]:
            raise ConfigError(f"max_new_tokens must be one of {cfg['generation']['max_new_tokens_candidates']}")
        cfg["generation"]["max_new_tokens"] = int(args.max_new_tokens)
    max_new = int(decode_config(cfg)["max_new_tokens"])
    n_q = args.questions or cfg["pools"][pool]["questions"]
    depth = args.depth or cfg["pools"][pool]["depth_per_model"]
    log = read_json(paths.pilot / "pilot_log.json", default={"rounds": []})
    tch = task_config_hash(cfg)
    task_hashes = {r["task_config_hash"] for r in log["rounds"]} | {tch}
    if len(task_hashes) > 2:
        raise ConfigError("only one task-difficulty adjustment is allowed (two task configurations piloted already)")
    if _frozen_path(args.config, cfg).exists() and not args.allow_after_freeze:
        raise ConfigError("a frozen config already exists; pilots happen before the freeze")
    rows = Q.generate_pool(cfg, pool, n_q)
    qfile = paths.questions_pool(pool)
    if qfile.exists():
        old = Q.load_pool(qfile)
        if sha256_obj(old) != sha256_obj(rows):
            raise ConfigError(f"{qfile} exists with different content (task changed?). Use a new --round.")
    else:
        Q.save_pool(qfile, rows)
    specs = _pilot_specs(cfg, paths)
    ledger = _ledger(cfg, paths)
    witness = _witness_map(cfg, rows) if cfg["engine"]["backend"] == "mock" else None
    statuses = {}
    for role in ("base", "rlvr"):
        store = GenerationStore(paths.generations_file(pool, role))
        st = collect(cfg, store, ledger, f"pilot/{pool}/{role}", pool, role, rows, depth, specs[role],
                     lambda: make_backend(cfg, witness), log=_log)
        statuses[role] = st
        if st["status"] == "budget_exhausted":
            _log("physical budget cap reached during the pilot")
            return EXIT_BUDGET
    scores = score_all(cfg, paths, log=_log)
    sub = scores[scores["pool"] == pool]
    wall = {r: ledger.data["by_run"].get(f"pilot/{pool}/{r}", {}).get("wall_time_s") for r in ("base", "rlvr")}
    summary = _summarize_scores(sub, wall)
    n_numbers = {q["record_id"]: len(q["numbers"]) for q in rows}
    ok = sub[sub["status"] == "ok"].assign(n_numbers=lambda d: d["record_id"].map(n_numbers))
    for role, g in ok.groupby("model_role"):
        summary[role]["accuracy_by_n_numbers"] = {int(k): round(float(v), 4)
                                                  for k, v in g.groupby("n_numbers")["correct"].mean().items()}
    rec = _pilot_recommendation(summary, max_new, cfg["generation"]["max_new_tokens_candidates"])
    gens = {}
    for role in ("base", "rlvr"):
        gens.update(GenerationStore(paths.generations_file(pool, role)).latest())
    (paths.pilot / f"{pool}_review.md").write_text(_review_md(sub, gens, {q["record_id"]: q for q in rows}),
                                                   encoding="utf-8")
    out = {"time": utc_now(), "pool": pool, "round": args.round, "questions": n_q, "depth": depth,
           "max_new_tokens": max_new, "prompt_format": cfg["prompt"]["format"], "task_config_hash": tch,
           "decode_config_hash": decode_config_hash(cfg), "decode_config": decode_config(cfg),
           "model_specs": specs, "summary": summary, "recommendation": rec,
           "engine": {r: statuses[r].get("engine_fingerprint") for r in statuses},
           "effective_params_example": {r: statuses[r].get("effective_params_example") for r in statuses},
           "ledger_totals": ledger.totals, "tokenizer_input_token_check": _input_token_check(sub)}
    write_json(paths.pilot / f"{pool}_summary.json", out)
    log["rounds"].append({"pool": pool, "task_config_hash": tch, "max_new_tokens": max_new, "time": out["time"]})
    write_json(paths.pilot / "pilot_log.json", log)
    _log(json.dumps({r: {k: v for k, v in s.items() if k != "per_question_accuracy"} for r, s in summary.items()},
                    indent=2))
    _log("RECOMMENDATION: " + rec)
    _log(f"Review {paths.pilot / (pool + '_review.md')} before freezing.")
    return 0


def _input_token_check(scores_sub: pd.DataFrame) -> dict:
    """The same input string should tokenize to the same length under both tokenizers."""
    if "input_tokens" not in scores_sub or scores_sub["input_tokens"].isna().all():
        return {"checked": False}
    piv = scores_sub[scores_sub["status"] == "ok"].groupby(["record_id", "model_role"])["input_tokens"].first().unstack()
    if not {"base", "rlvr"} <= set(piv.columns):
        return {"checked": False}
    diff = (piv["base"] != piv["rlvr"]).sum()
    return {"checked": True, "questions_with_different_input_length": int(diff)}


# ============================================================================ freeze
def _frozen_path(config_path: Path, cfg: dict | None = None) -> Path:
    """configs/frozen.yaml, or the name in paths.frozen_name."""
    name = ((cfg or {}).get("paths") or {}).get("frozen_name") or "frozen.yaml"
    return Path(config_path).resolve().parent / name


def verify_frozen(cfg: dict) -> str:
    fz = cfg.get("freeze") or {}
    h = config_hash(cfg)
    if fz.get("freeze_hash") != h:
        raise ConfigError(f"frozen config hash mismatch (stored {fz.get('freeze_hash')}, recomputed {h}); "
                          "the frozen config was edited after the freeze or not written by `freeze`")
    return h


def cmd_freeze(args) -> int:
    cfg = load_config(args.config)
    paths = Paths(cfg).ensure()
    out_path = Path(args.output) if args.output else _frozen_path(args.config, cfg)
    formal_exist = any(paths.generations_file(p, r).exists() for p in ("audit", "reference") for r in ("base", "rlvr"))
    if out_path.exists() and not args.force:
        raise ConfigError(f"{out_path} already exists; pass --force to overwrite it")
    if out_path.exists() and formal_exist:
        raise ConfigError("formal generations already exist; re-freezing is not allowed")
    if not args.reviewed:
        raise ConfigError("run with --reviewed after reading the pilot review file(s)")
    max_new = int(args.max_new_tokens)
    if max_new not in cfg["generation"]["max_new_tokens_candidates"]:
        raise ConfigError("max_new_tokens must be one of the configured candidates")
    cfg["generation"]["max_new_tokens"] = max_new
    summaries = {p: read_json(paths.pilot / f"{p}_summary.json") for p in PILOT_POOLS}
    summaries = {p: s for p, s in summaries.items() if s}
    if not summaries:
        raise ConfigError("no pilot summary found; run `pilot` first")
    tch = task_config_hash(cfg)
    dch = decode_config_hash(cfg)
    matching = [p for p, s in summaries.items() if s["decode_config_hash"] == dch and s["task_config_hash"] == tch]
    if not matching:
        raise ConfigError(f"no pilot round used exactly this task/prompt/decode configuration with "
                          f"max_new_tokens={max_new}")
    specs = summaries[matching[-1]]["model_specs"]
    engines = summaries[matching[-1]]["engine"]
    stop_ids = {r: (engines.get(r) or {}).get("stop_token_ids") for r in ("base", "rlvr")}
    if stop_ids["base"] != stop_ids["rlvr"]:
        raise ConfigError(f"stop token ids differ between models: {stop_ids}")
    bos_seen = {r: (engines.get(r) or {}).get("adds_bos_token") for r in ("base", "rlvr")}
    if None not in bos_seen.values() and bos_seen["base"] != bos_seen["rlvr"]:
        raise ConfigError(f"the tokenizers differ in adding BOS: {bos_seen}")
    # budget projection from measured pilot lengths
    pilot_mean = {r: summaries[matching[-1]]["summary"][r]["output_tokens"]["mean"] for r in ("base", "rlvr")}
    ledger = _ledger(cfg, paths)
    planned = {p: cfg["pools"][p]["questions"] * cfg["pools"][p]["depth_per_model"] for p in ("audit", "reference")}
    proj_tokens = sum(n * pilot_mean[r] for n in planned.values() for r in ("base", "rlvr"))
    proj_calls = 2 * sum(planned.values())
    projection = {"pilot_mean_output_tokens": pilot_mean, "projected_formal_output_tokens": proj_tokens,
                  "projected_formal_generations": proj_calls, "spent_so_far": dict(ledger.totals),
                  "cap_output_tokens": ledger.max_output_tokens, "cap_generations": ledger.max_generations}
    over = (proj_tokens + ledger.totals["output_tokens"] > ledger.max_output_tokens or
            proj_calls + ledger.totals["physical_calls"] > ledger.max_generations)
    projection["projected_to_exceed_caps"] = over
    if over and not args.acknowledge_budget_risk:
        _log(json.dumps(projection, indent=2))
        raise ConfigError("the pilot-based projection exceeds a physical cap; collection would stop early and only "
                          "a partial descriptive analysis would be possible. Re-run freeze with "
                          "--acknowledge-budget-risk to accept that, or choose a smaller max_new_tokens.")
    for role in ("base", "rlvr"):
        cfg["models"][role]["revision"] = specs[role]["revision"]
        cfg["models"][role]["tokenizer_revision"] = specs[role]["tokenizer_revision"]
    if cfg["verifier"]["version"] not in SUPPORTED_VERSIONS:
        raise ConfigError(f"verifier.version must be one of {SUPPORTED_VERSIONS}")
    cfg["resolved"] = {"generator": Q.generator_info(), "verifier_version": cfg["verifier"]["version"],
                       "stop_token_ids": stop_ids["base"], "pilot_rounds_used": matching,
                       "pilot_summary_sha256": {p: sha256_file(paths.pilot / f"{p}_summary.json") for p in summaries},
                       "budget_projection": projection,
                       "question_seed_intervals": Q.check_seed_intervals(cfg)["intervals"]}
    cfg.pop("freeze", None)
    cfg["freeze"] = {"freeze_hash": config_hash(cfg), "frozen_at": utc_now(),
                     "source_config": str(args.config), "source_config_sha256": sha256_file(args.config)}
    dump_yaml(cfg, out_path)
    verify_frozen(load_config(out_path))
    # formal questions are generated only now
    qinfo, all_rows = {}, []
    for pool in ("audit", "reference"):
        rows = Q.generate_pool(cfg, pool)
        qinfo[pool] = {"n": len(rows), "sha256": Q.save_pool(paths.questions_pool(pool), rows),
                       "seed_interval": list(Q.pool_seed_interval(cfg, pool))}
        all_rows += rows
    for p in summaries:
        all_rows += Q.load_pool(paths.questions_pool(p))
    from .common import write_jsonl
    write_jsonl(paths.questions_all, all_rows)
    manifest = {
        "experiment_id": cfg["experiment"]["name"], "created": utc_now(),
        "freeze_hash": cfg["freeze"]["freeze_hash"], "frozen_config": str(out_path),
        "models": specs, "verifier_version": cfg["verifier"]["version"], "generator": cfg["resolved"]["generator"],
        "prompt_format": cfg["prompt"]["format"], "decode_config": decode_config(cfg),
        "decode_config_hash": dch, "stop_token_ids": stop_ids["base"],
        "questions": qinfo, "duplicates": Q.duplicate_report(all_rows), "code": _code_version(),
        "packages": _pkg_versions(), "pilot_engines": engines, "runs": {},
    }
    write_json(paths.manifest, manifest)
    _log(f"frozen -> {out_path} (hash {cfg['freeze']['freeze_hash'][:16]}...), formal questions written")
    return 0


# ============================================================================ collect / score
def _load_frozen(args) -> tuple[dict, Paths, dict]:
    cfg = load_config(args.config)
    h = verify_frozen(cfg)
    paths = Paths(cfg).ensure()
    manifest = read_json(paths.manifest)
    if not manifest or manifest.get("freeze_hash") != h:
        raise ConfigError("artifacts/manifest.json does not belong to this frozen config")
    return cfg, paths, manifest


def cmd_collect(args) -> int:
    cfg, paths, manifest = _load_frozen(args)
    pool = args.pool
    if pool not in ("audit", "reference"):
        raise ConfigError("collect is for the formal pools (audit, reference)")
    qfile = paths.questions_pool(pool)
    if sha256_file(qfile) != manifest["questions"][pool]["sha256"]:
        raise ConfigError(f"{qfile} differs from the frozen question file")
    rows = Q.load_pool(qfile)
    lane = None
    if args.lane:
        if not args.model:
            raise ConfigError("--lane needs --model: a lane is one (pool, model) pair")
        lane = f"{pool}-{args.model}"
    ledger = _ledger(cfg, paths, lane)
    witness = _witness_map(cfg, rows) if cfg["engine"]["backend"] == "mock" else None
    roles = [args.model] if args.model else ["base", "rlvr"]
    depth = int(cfg["pools"][pool]["depth_per_model"])
    deadline = float(args.deadline_epoch) if args.deadline_epoch else None
    import time as _time
    for role in roles:
        spec = {"role": role, **manifest["models"][role]}
        store = GenerationStore(paths.generations_file(pool, role))
        n_done = sum(1 for r in store.latest().values() if r.get("status") == "ok")
        min_left = float(os.environ.get("RLVR_MIN_SECONDS_TO_START_MODEL", 60 * MIN_MINUTES_TO_START_MODEL))
        if deadline is not None and n_done < depth * len(rows) and deadline - _time.time() < min_left:
            _log(f"{pool}/{role}: less than {min_left:.0f} s left in this job; not loading the model")
            return EXIT_TIME
        st = collect(cfg, store, ledger, f"formal/{pool}/{role}", pool,
                     role, rows, depth, spec, lambda: make_backend(cfg, witness), log=_log, deadline=deadline)
        with dir_lock(paths.root / ".manifest.lock"):   # parallel lanes update the same manifest
            manifest = read_json(paths.manifest)
            manifest["runs"].setdefault(f"{pool}/{role}", []).append(
                {"time": utc_now(), **{k: v for k, v in st.items() if k != "effective_params_example"},
                 "effective_params_example": st.get("effective_params_example")})
            write_json(paths.manifest, manifest)
        _log(f"{pool}/{role}: {st['status']} (generated {st['generated']}, failed {st['failed']})")
        if st["status"] == "budget_exhausted":
            _log("Physical cap reached. Report the completed scale; only a partial descriptive analysis is allowed.")
            return EXIT_BUDGET
        if st["status"] == "time_budget":
            return EXIT_TIME
    return 0


def cmd_collect_status(args) -> int:
    """Exit 0 when every formal (pool, model) bank is complete, 1 otherwise; prints the counts."""
    cfg, paths, _ = _load_frozen(args)
    prog = _collection_progress(cfg, paths)
    for k, v in prog.items():
        print(f"{k:16s} {v['done']:>6d} / {v['needed']:<6d} {'complete' if v['complete'] else ''}")
    return 0 if all(v["complete"] for v in prog.values()) else 1


def cmd_score(args) -> int:
    cfg, paths, _ = _load_frozen(args)
    score_all(cfg, paths, log=_log)
    return 0


# ============================================================================ analysis
def _record_order(paths: Paths, pool: str) -> list[str]:
    return [q["record_id"] for q in sorted(Q.load_pool(paths.questions_pool(pool)), key=lambda r: r["index"])]


def _bank(cfg: dict, paths: Paths, pool: str, partial: bool) -> RolloutBank:
    scores = pd.read_parquet(paths.scores)
    return RolloutBank.from_scores(scores, pool, int(cfg["pools"][pool]["depth_per_model"]),
                                   _record_order(paths, pool), partial=partial)


def _decompose(cfg: dict, paths: Paths, bank: RolloutBank, pool: str) -> dict:
    """Split W into the part explained by how many numbers a question has and the rest."""
    from .decomposition import decompose_w
    n_numbers = {q["record_id"]: len(q["numbers"]) for q in Q.load_pool(paths.questions_pool(pool))}
    groups = [n_numbers[r] for r in bank.record_ids]
    kB = bank.arms["base"].correct.sum(1)
    kR = bank.arms["rlvr"].correct.sum(1)
    n = np.full(len(kB), bank.depth)
    rng = np.random.default_rng(int(cfg["experiment"]["master_seed"]) + (1 if pool == "audit" else 0))
    res = decompose_w(kB, n, kR, n, groups, int(cfg["replay"]["bootstrap_replicates"]),
                      float(cfg["experiment"]["alpha"]), rng)
    return {"attribute": "n_numbers", "pool": pool, "depth": bank.depth, **res}


def cmd_analyze_reference(args) -> int:
    cfg, paths, _ = _load_frozen(args)
    out = {"time": utc_now(), "note": "reference estimates are estimates, not ground truth"}
    ref = _bank(cfg, paths, "reference", args.partial)
    out["reference"] = analyze_full_bank(ref, cfg, "reference", partial=args.partial)
    try:
        aud = _bank(cfg, paths, "audit", args.partial)
        out["audit_full_bank_descriptive"] = analyze_full_bank(aud, cfg, "audit_full_bank", partial=args.partial)
    except Exception as exc:  # noqa: BLE001
        aud = None
        out["audit_full_bank_descriptive"] = {"error": repr(exc)}
    out["decomposition_by_n_numbers"] = {"reference": _decompose(cfg, paths, ref, "reference")}
    if aud is not None:
        out["decomposition_by_n_numbers"]["audit_full_bank"] = _decompose(cfg, paths, aud, "audit")
    write_json(paths.reference_summary, out)
    r = out["reference"]
    _log(f"reference: m={r['n_questions']} mean_gain={r['estimates']['mean_gain']:.4f} "
         f"W_count={r['estimates']['w_count_unclipped']:.5f} bootstrap={r.get('bootstrap_count')}")
    return 0


def cmd_replay(args) -> int:
    cfg, paths, _ = _load_frozen(args)
    bank = _bank(cfg, paths, "audit", args.partial)
    if len(bank.record_ids) < 4:
        raise ConfigError(f"only {len(bank.record_ids)} complete audit questions; too few to replay any design")
    repeats = args.repeats or int(cfg["replay"]["repeats"])

    def prog(i, n):
        if i % max(1, n // 10) == 0 or i == n:
            _log(f"  replay {i}/{n}")

    _log(f"main replays on audit bank ({len(bank.record_ids)} questions x {bank.depth})")
    res, cons = run_replays(bank, cfg, repeats, control=False, partial=args.partial, progress=prog)
    ctrl_res, ctrl_cons = [], []
    c_repeats = args.repeats or int(cfg["control"]["repeats"])
    for role in ("base", "rlvr"):
        cb = control_bank(bank, role, int(cfg["experiment"]["master_seed"]))
        _log(f"same-checkpoint control on {role} ({cb.depth} vs {cb.depth} rollouts)")
        r2, c2 = run_replays(cb, cfg, c_repeats, control=True, partial=args.partial, progress=prog)
        full = analyze_full_bank(cb, cfg, f"control_{role}_full", partial=args.partial)
        e = full["estimates"]
        r2 = pd.concat([r2, pd.DataFrame([{
            "replay_id": -1, "design": "full_control_bank", "bank_label": cb.label, "data_pool": "audit",
            "feasible": True, "n_questions": full["n_questions"], "depths": json.dumps([cb.depth]),
            "mean_gain": e["mean_gain"], "naive_variance": e["naive_variance"],
            "noise_correction": e["noise_correction"], "w_count_unclipped": e["w_count_unclipped"],
            "w_pair_unclipped": full.get("paired_check", {}).get("w_pair_unclipped"),
            "interval_method": "bootstrap_count_approx", "interval_scope": "approximate",
            "interval_low": full.get("bootstrap_count", {}).get("low"),
            "interval_high": full.get("bootstrap_count", {}).get("high"),
            "decision_label": full.get("bootstrap_count", {}).get("label"),
            "analysis_mode": "partial_descriptive" if args.partial else "full"}])], ignore_index=True)
        ctrl_res.append(r2)
        ctrl_cons.append(c2)
    ok = bool(res["isolation_ok"].dropna().all()) and all(bool(r["isolation_ok"].dropna().all()) for r in ctrl_res)
    res.to_parquet(paths.replay_results, index=False)
    pd.concat(ctrl_res, ignore_index=True).to_parquet(paths.control_results, index=False)
    pd.concat([cons] + ctrl_cons, ignore_index=True).to_parquet(paths.replay_consumption, index=False)
    _log(f"replay done; isolation checks all passed: {ok}")
    return 0 if ok else 1


def cmd_failure_modes(args) -> int:
    """Why each model fails: outcome shares, question dependence, answers found elsewhere in
    the text, and W split by the operators in the generator's solution. No inference."""
    from .failure_modes import FORMAL_POOLS, ROLES, analyze_failure_modes, render_examples, render_markdown
    cfg, paths, _ = _load_frozen(args)
    scores = pd.read_parquet(paths.scores)
    questions, raw = {}, {}
    for pool in FORMAL_POOLS:
        qp = paths.questions_pool(pool)
        if not qp.exists():
            continue
        questions[pool] = Q.load_pool(qp)
        for role in ROLES:
            for rid, rec in GenerationStore(paths.generations_file(pool, role)).latest().items():
                if rec.get("status") == "ok":
                    raw[rid] = rec.get("raw_output") or ""
    if not raw:
        raise ConfigError(f"failure-modes reads the raw outputs in {paths.generations}, and there are none")
    _log(f"failure modes: {len(raw)} raw outputs from pools {sorted(questions)}")
    res, examples = analyze_failure_modes(
        scores, questions, raw, allow_unary=bool(cfg["verifier"].get("allow_unary_minus", False)),
        replicates=int(cfg["replay"]["bootstrap_replicates"]), alpha=float(cfg["experiment"]["alpha"]),
        seed=int(cfg["experiment"]["master_seed"]) + 7)
    write_json(paths.failure_modes, {"time": utc_now(), "verifier_version": cfg["verifier"]["version"],
                                     "max_new_tokens": decode_config(cfg)["max_new_tokens"], "pools": res})
    paths.failure_modes_md.write_text("\n".join(render_markdown(res, heading="# Failure modes")) + "\n",
                                      encoding="utf-8")
    paths.failure_examples_md.write_text("\n".join(render_examples(examples)) + "\n", encoding="utf-8")
    for pool, r in res.items():
        for row in r["outcomes"]:
            if row["role"] == "rlvr":
                s = row["shares"]
                _log(f"  {pool} rlvr {row['n_numbers']}: correct {s['correct']:.3f} truncated {s['truncated']:.3f} "
                     f"form {s['form']:.3f} rules {s['rules']:.3f} wrong_value {s['wrong_value']:.3f}")
    _log(f"wrote {paths.failure_modes_md} and {paths.failure_examples_md}")
    return 0


def cmd_pilot_diagnose(args) -> int:
    """Before the freeze: why pilot outputs fail (truncation, what is in the box, answers written
    elsewhere). Reads the pilot files of the experiment's default config; no inference."""
    from .failure_modes import diagnose_pilot
    cfg = load_config(args.config)
    paths = Paths(cfg)
    pool = args.pool
    rows = Q.load_pool(paths.questions_pool(pool))
    scores = pd.read_parquet(paths.scores)
    scores = scores[scores["pool"] == pool]
    raw = {}
    for role in ("base", "rlvr"):
        for rid, rec in GenerationStore(paths.generations_file(pool, role)).latest().items():
            raw[rid] = rec.get("raw_output") or ""
    lines = diagnose_pilot(scores, rows, raw, allow_unary=bool(cfg["verifier"].get("allow_unary_minus", False)))
    out = paths.pilot / f"{pool}_diagnosis.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\n(written to {out})")
    return 0


def cmd_handoff(args) -> int:
    """One zip with the code at git HEAD and every listed experiment's results (no raw outputs)."""
    from .handoff import build_handoff
    exps = {}
    for item in args.experiment:
        label, _, path = item.partition("=")
        if not label or not path:
            raise ConfigError(f"--experiment wants LABEL=FROZEN_CONFIG, got {item!r}")
        exps[label] = Path(path)
    root = Path(args.project_root) if args.project_root else Path.cwd()
    s = build_handoff(root, exps, Path(args.out), include_logs=args.with_logs)
    _log(f"handoff -> {s['zip']} ({s['zip_bytes'] / 1e6:.1f} MB, {s['members']} files); code: {s['code']['source']} "
         f"{s['code']['git_commit']}, uncommitted changes: {s['code']['uncommitted_changes']}")
    for label, e in s["experiments"].items():
        _log(f"  {label}: {e['result_files']} result files ({e['result_bytes'] / 1e6:.1f} MB), "
             f"{e['raw_files_listed']} raw files listed with sha256")
    if s["code"]["uncommitted_changes"]:
        _log("WARNING: the working tree has uncommitted changes; the zip holds the code at HEAD")
    return 0


def cmd_export_results(args) -> int:
    """Write each experiment's results (no raw outputs) to a folder, e.g. results/ in the repository."""
    from .handoff import export_results
    exps = {}
    for item in args.experiment:
        label, _, path = item.partition("=")
        if not label or not path:
            raise ConfigError(f"--experiment wants LABEL=FROZEN_CONFIG, got {item!r}")
        exps[label] = Path(path)
    root = Path(args.project_root) if args.project_root else Path.cwd()
    for label, e in export_results(root, exps, Path(args.out_dir)).items():
        _log(f"{label}: {e['result_files']} result files ({e['result_bytes'] / 1e6:.1f} MB) -> "
             f"{Path(args.out_dir) / label}; {e['raw_files_listed']} raw files listed in RAW_DATA.tsv")
    return 0


def cmd_report(args) -> int:
    from .reporting import make_report
    cfg, paths, manifest = _load_frozen(args)
    make_report(cfg, paths, manifest, log=_log)
    return 0


# ============================================================================ compare verifiers (pilot only)
def cmd_compare_verifiers(args) -> int:
    """Re-score one pilot round's raw outputs with every verifier version, side by side.
    Reads files only; used to choose the verifier before the freeze."""
    from .verifier import verify
    cfg = load_config(args.config)
    paths = Paths(cfg)
    pool = args.pool
    if pool not in PILOT_POOLS:
        raise ConfigError("compare-verifiers is for pilot rounds only (choose before freezing)")
    qs = {q["record_id"]: q for q in Q.load_pool(paths.questions_pool(pool))}
    allow_unary = bool(cfg["verifier"].get("allow_unary_minus", False))
    rows = []
    for role in ("base", "rlvr"):
        for rec in GenerationStore(paths.generations_file(pool, role)).latest().values():
            if rec["status"] != "ok":
                continue
            q = qs[rec["record_id"]]
            for ver in SUPPORTED_VERSIONS:
                r = verify(rec["raw_output"], q["numbers"], q["target"], bool(rec["truncated"]), allow_unary, version=ver)
                rows.append({"role": role, "version": ver, "n_numbers": len(q["numbers"]), "correct": r.correct,
                             "reason": r.failure_reason or "correct"})
    df = pd.DataFrame(rows)
    _log(f"pool {pool}: accuracy by verifier version (config currently uses {cfg['verifier']['version']})\n")
    acc = df.pivot_table(index="version", columns="role", values="correct", aggfunc="mean").reindex(SUPPORTED_VERSIONS)
    _log(acc.round(3).to_string())
    _log("\naccuracy by number count:")
    _log(df.pivot_table(index="version", columns=["role", "n_numbers"], values="correct", aggfunc="mean")
         .reindex(SUPPORTED_VERSIONS).round(3).to_string())
    _log("\nfailure reasons:")
    _log(df.groupby(["role", "version"])["reason"].value_counts().unstack(fill_value=0).to_string())
    return 0


# ============================================================================ main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rlvr_audit", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--config", required=True, type=Path)
        sp.set_defaults(fn=fn)
        return sp

    add("preflight", cmd_preflight, "environment, model, generator, budget and feasibility checks (no inference)")
    sp = add("pilot", cmd_pilot, "small pilot on both models")
    sp.add_argument("--round", type=int, default=1, choices=[1, 2, 3],
                    help="1=pilot, 2=extra small round (e.g. 8192 test), 3=re-pilot after one difficulty change")
    sp.add_argument("--max-new-tokens", type=int, default=None)
    sp.add_argument("--questions", type=int, default=None)
    sp.add_argument("--depth", type=int, default=None)
    sp.add_argument("--allow-after-freeze", action="store_true", help=argparse.SUPPRESS)
    sp = add("freeze", cmd_freeze, "write the frozen config (configs/frozen.yaml or paths.frozen_name), "
                                   "manifest and the formal question pools")
    sp.add_argument("--max-new-tokens", type=int, required=True)
    sp.add_argument("--reviewed", action="store_true", help="confirm the pilot outputs were read by a person")
    sp.add_argument("--acknowledge-budget-risk", action="store_true")
    sp.add_argument("--force", action="store_true", help="replace frozen.yaml when no formal generations exist")
    sp.add_argument("--output", default=None)
    sp = add("collect", cmd_collect, "generate a formal pool (resumable)")
    sp.add_argument("--pool", required=True, choices=["audit", "reference"])
    sp.add_argument("--model", choices=["base", "rlvr"], default=None)
    sp.add_argument("--resume", action="store_true", help="accepted for clarity; collection always resumes")
    sp.add_argument("--deadline-epoch", type=float, default=None,
                    help="start no new chunk after this time (epoch seconds); exit code 4 if work remains")
    sp.add_argument("--lane", action="store_true",
                    help="parallel collection: this job owns one (pool, model) pair and its own cost ledger")
    add("collect-status", cmd_collect_status, "formal collection progress; exit 0 when all banks are complete")
    add("score", cmd_score, "score all raw generations with the frozen verifier")
    sp = add("analyze-reference", cmd_analyze_reference, "estimates on the independent reference pool")
    sp.add_argument("--partial", action="store_true")
    sp = add("replay", cmd_replay, "budgeted replays + same-checkpoint control on the audit bank")
    sp.add_argument("--partial", action="store_true")
    sp.add_argument("--repeats", type=int, default=None, help="override replay.repeats (e.g. for a quick look)")
    add("failure-modes", cmd_failure_modes, "why each model fails (reads scores and raw outputs; no inference)")
    add("report", cmd_report, "figures and report.md")
    sp = sub.add_parser("handoff", help="one zip: code at git HEAD + results of the listed experiments")
    sp.add_argument("--out", required=True)
    sp.add_argument("--experiment", action="append", required=True, metavar="LABEL=FROZEN_CONFIG")
    sp.add_argument("--project-root", default=None)
    sp.add_argument("--with-logs", action="store_true", help="also pack the logs/ folder (Slurm job logs)")
    sp.set_defaults(fn=cmd_handoff)
    sp = sub.add_parser("export-results", help="write the experiments' results (no raw outputs) to a folder")
    sp.add_argument("--out-dir", required=True)
    sp.add_argument("--experiment", action="append", required=True, metavar="LABEL=FROZEN_CONFIG")
    sp.add_argument("--project-root", default=None)
    sp.set_defaults(fn=cmd_export_results)
    sp = add("pilot-diagnose", cmd_pilot_diagnose, "why pilot outputs fail (before the freeze; no inference)")
    sp.add_argument("--pool", default="pilot", choices=list(PILOT_POOLS))
    sp = add("compare-verifiers", cmd_compare_verifiers, "re-score a pilot round with every verifier version (no inference)")
    sp.add_argument("--pool", default="pilot_r3", choices=list(PILOT_POOLS))
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except (ConfigError, IncompleteBankError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
