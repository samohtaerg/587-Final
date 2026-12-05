"""End-to-end plumbing test with the TEST-ONLY mock backend in a temporary directory.

It checks wiring (freeze hash, resume, scoring, replay isolation, report stamping); its
numbers mean nothing and it never writes into the project's artifacts/ folder."""
import json
import os
from pathlib import Path

import pandas as pd
import pytest
import yaml

from rlvr_audit.cache import GenerationStore
from rlvr_audit.cli import main

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def smoke(tmp_path, monkeypatch):
    monkeypatch.setenv("RLVR_AUDIT_ALLOW_MOCK", "1")
    cfg = yaml.safe_load((ROOT / "configs" / "countdown_default.yaml").read_text())
    cfg["engine"]["backend"] = "mock"
    cfg["engine"]["chunk_size"] = 50
    cfg["paths"]["artifacts"] = str(tmp_path / "artifacts_smoke")
    cfg["pools"]["pilot"] = {"questions": 4, "depth_per_model": 4, "seed_block": 1}
    cfg["pools"]["audit"] = {"questions": 40, "depth_per_model": 32, "seed_block": 10}
    cfg["pools"]["reference"] = {"questions": 10, "depth_per_model": 64, "seed_block": 20}
    cfg["replay"]["budgets"] = [256, 512]
    cfg["replay"]["bootstrap_replicates"] = 50
    cdir = tmp_path / "configs"
    cdir.mkdir()
    (cdir / "countdown_default.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    return cdir, tmp_path / "artifacts_smoke"


def test_full_pipeline_with_mock_backend(smoke):
    cdir, art = smoke
    default, frozen = str(cdir / "countdown_default.yaml"), str(cdir / "frozen.yaml")
    assert main(["preflight", "--config", default]) == 0
    assert main(["pilot", "--config", default]) == 0
    assert (art / "pilot" / "pilot_review.md").exists()
    review = (art / "pilot" / "pilot_review.md").read_text()
    assert review.count("## ") >= 10
    # freezing requires an explicit review acknowledgement
    assert main(["freeze", "--config", default, "--max-new-tokens", "4096"]) == 2
    assert main(["freeze", "--config", default, "--max-new-tokens", "4096", "--reviewed"]) == 0
    assert main(["freeze", "--config", default, "--max-new-tokens", "4096", "--reviewed"]) == 2  # no overwrite
    # an edited frozen config is refused
    txt = Path(frozen).read_text()
    Path(frozen).write_text(txt.replace("temperature: 0.7", "temperature: 0.8"))
    assert main(["collect", "--config", frozen, "--pool", "audit"]) == 2
    Path(frozen).write_text(txt)

    assert main(["collect", "--config", frozen, "--pool", "audit"]) == 0
    n_before = len(GenerationStore(art / "generations" / "audit" / "base.jsonl").all_records())
    assert main(["collect", "--config", frozen, "--pool", "audit", "--resume"]) == 0  # resume = no new calls
    assert len(GenerationStore(art / "generations" / "audit" / "base.jsonl").all_records()) == n_before == 40 * 32
    assert main(["collect", "--config", frozen, "--pool", "reference"]) == 0
    assert main(["score", "--config", frozen]) == 0
    scores = pd.read_parquet(art / "scores.parquet")
    assert not scores["request_id"].duplicated().any()
    n_scores = len(scores)
    assert main(["score", "--config", frozen]) == 0  # rescoring does not duplicate
    assert len(pd.read_parquet(art / "scores.parquet")) == n_scores

    assert main(["analyze-reference", "--config", frozen]) == 0
    assert main(["replay", "--config", frozen, "--repeats", "3"]) == 0
    rep = pd.read_parquet(art / "replay_results.parquet")
    assert rep["isolation_ok"].dropna().all()
    md256 = rep[(rep["design"] == "multidepth") & (rep["budget_requested"] == 256)]
    assert (~md256["feasible"].astype(bool)).all()
    assert set(rep["interval_method"].dropna()) >= {"bootstrap_count_approx", "bootstrap_pair_approx",
                                                     "conservative_pair_interval", "tail_multiscale"}
    assert (rep["budget_used"] <= rep["budget_requested"]).all()
    cons = pd.read_parquet(art / "replay_consumption.parquet")
    assert all(r.startswith("audit-") for r in cons["record_id"])   # the reference pool is never read
    ctrl = pd.read_parquet(art / "control_results.parquet")
    assert set(ctrl["bank_label"].dropna()) == {"control_base", "control_rlvr"}
    assert not ctrl["design"].isin(["uniform_n32", "multidepth"]).any()

    assert main(["failure-modes", "--config", frozen]) == 0
    fm = json.loads((art / "failure_modes.json").read_text())
    assert set(fm["pools"]) == {"reference", "audit"}
    for pool in fm["pools"].values():
        for row in pool["outcomes"]:
            assert abs(sum(row["shares"].values()) - 1) < 1e-9
    # mock failures 'FINAL: <witness> + 0' contain the witness only as an operand of a longer
    # expression, which does not count as a correct expression elsewhere
    aud_found = [r for r in fm["pools"]["audit"]["found_elsewhere"] if r["n_numbers"] == "all"]
    assert all(r["by_failure_group"]["rules"]["found_share"] == 0 for r in aud_found)
    assert all(r["by_failure_group"]["rules"]["failures"] > 0 for r in aud_found)
    assert (art / "failure_modes.md").exists() and (art / "failure_examples.md").exists()

    assert main(["report", "--config", frozen]) == 0
    report = (art / "report.md").read_text()
    assert "MOCK BACKEND" in report
    assert "## 4c. Why does each model fail?" in report
    for bank in ("control_base", "control_rlvr"):       # both control banks appear with their replays
        assert f"| {bank} | uniform_n4 |" in report
    assert "## 4b. Where does the heterogeneity come from?" in report
    summary = json.loads((art / "reference_summary.json").read_text())
    assert summary["decomposition_by_n_numbers"]["audit_full_bank"]["valid"]
    for f in ("fig1_gain_heterogeneity", "fig2_equal_budget", "fig3_intervals", "fig4_same_checkpoint_control",
              "fig5_where_heterogeneity_comes_from"):
        assert (art / "figures" / f"{f}.png").exists()
    costs = json.loads((art / "physical_costs.json").read_text())
    assert costs["totals"]["physical_calls"] == 2 * (4 * 4 + 40 * 32 + 10 * 64)


def test_budget_cap_stops_collection_and_keeps_progress(smoke, monkeypatch):
    cdir, art = smoke
    cfg = yaml.safe_load((cdir / "countdown_default.yaml").read_text())
    cfg["experiment"]["max_physical_generations"] = 32 + 1000   # pilot (32) + part of the audit pool
    (cdir / "countdown_default.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    default, frozen = str(cdir / "countdown_default.yaml"), str(cdir / "frozen.yaml")
    assert main(["pilot", "--config", default]) == 0
    assert main(["freeze", "--config", default, "--max-new-tokens", "4096", "--reviewed",
                 "--acknowledge-budget-risk"]) == 0
    assert main(["collect", "--config", frozen, "--pool", "audit"]) == 3
    costs = json.loads((art / "physical_costs.json").read_text())
    assert costs["totals"]["physical_calls"] <= 32 + 1000 and costs["stops"]
    assert main(["score", "--config", frozen]) == 0
    assert main(["replay", "--config", frozen, "--repeats", "1"]) == 2  # incomplete pool: full analysis refused


def test_experiment_2_pipeline_with_mock_backend(tmp_path, monkeypatch):
    """The DeepScaleR config runs end to end (mock backend) and keeps its own frozen file and artifacts."""
    monkeypatch.setenv("RLVR_AUDIT_ALLOW_MOCK", "1")
    cfg = yaml.safe_load((ROOT / "configs" / "deepscaler_countdown.yaml").read_text())
    cfg["engine"]["backend"] = "mock"
    cfg["engine"]["chunk_size"] = 64
    cfg["paths"]["artifacts"] = str(tmp_path / "artifacts_deepscaler")
    cfg["pools"]["pilot"] = {"questions": 4, "depth_per_model": 4, "seed_block": 1}
    cfg["pools"]["audit"] = {"questions": 24, "depth_per_model": 32, "seed_block": 10}
    cfg["pools"]["reference"] = {"questions": 10, "depth_per_model": 64, "seed_block": 20}
    cfg["replay"]["budgets"] = [256, 512]
    cfg["replay"]["bootstrap_replicates"] = 30
    cdir = tmp_path / "configs"
    cdir.mkdir()
    default = cdir / "deepscaler_countdown.yaml"
    default.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    frozen = cdir / "frozen_deepscaler.yaml"
    art = tmp_path / "artifacts_deepscaler"
    assert main(["pilot", "--config", str(default)]) == 0
    assert main(["pilot-diagnose", "--config", str(default)]) == 0
    assert (art / "pilot" / "pilot_diagnosis.md").exists()
    assert main(["freeze", "--config", str(default), "--max-new-tokens", "16384", "--reviewed"]) == 0
    assert frozen.exists() and not (cdir / "frozen.yaml").exists()
    fz = yaml.safe_load(frozen.read_text(encoding="utf-8"))
    assert fz["generation"]["max_new_tokens"] == 16384 and fz["verifier"]["version"] == "countdown-boxed-v5"
    # four parallel lanes, one (pool, model) pair each, each with its own cost ledger
    assert main(["collect-status", "--config", str(frozen)]) == 1
    for pool in ("audit", "reference"):
        for role in ("base", "rlvr"):
            assert main(["collect", "--config", str(frozen), "--pool", pool, "--model", role, "--lane"]) == 0
    assert main(["collect-status", "--config", str(frozen)]) == 0
    lanes = sorted(p.name for p in art.glob("physical_costs_*.json"))
    assert lanes == ["physical_costs_audit-base.json", "physical_costs_audit-rlvr.json",
                     "physical_costs_reference-base.json", "physical_costs_reference-rlvr.json"]
    man = json.loads((art / "manifest.json").read_text())
    assert {"audit/base", "audit/rlvr", "reference/base", "reference/rlvr"} <= set(man["runs"])
    for step in (["score"], ["analyze-reference"], ["replay", "--repeats", "2"], ["failure-modes"], ["report"]):
        assert main([step[0], "--config", str(frozen), *step[1:]]) == 0
    report = (art / "report.md").read_text()
    assert "agentica-org/DeepScaleR-1.5B-Preview" in report and "deepseek_r1_shared" in report
    assert "MOCK BACKEND" in report
