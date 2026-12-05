"""Cost ledger and the time-budgeted collection loop (mock backend, temporary files)."""
import os
import time
from pathlib import Path

import pytest
import yaml

from rlvr_audit.cache import CostLedger, GenerationStore
from rlvr_audit.generation import collect, make_backend
from rlvr_audit.questions import generate_pool

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def cfg(monkeypatch):
    monkeypatch.setenv("RLVR_AUDIT_ALLOW_MOCK", "1")
    c = yaml.safe_load((ROOT / "configs" / "countdown_default.yaml").read_text())
    c["engine"]["backend"] = "mock"
    c["engine"]["chunk_size"] = 8
    return c


def _spec(role):
    return {"role": role, "model_id": f"mock/{role}", "revision": f"rev-{role}", "tokenizer_revision": f"rev-{role}"}


def test_interrupted_chunk_is_charged_at_its_upper_bound(tmp_path):
    p = tmp_path / "costs.json"
    led = CostLedger(p, max_generations=1000, max_output_tokens=100_000)
    led.record("r", 10, 10, 0, 500, 100, 1.0)
    led.begin_chunk("r", 20, 4096)              # the job dies before record()
    led2 = CostLedger(p, 1000, 100_000)          # next job loads the ledger
    t = led2.totals
    assert t["physical_calls"] == 30 and t["interrupted_calls"] == 20
    assert t["interrupted_output_tokens_upper_bound"] == 20 * 4096
    assert led2.remaining_output_tokens() == 100_000 - 500 - 20 * 4096
    assert led2.data["in_flight"] is None and len(led2.data["interruptions"]) == 1
    led3 = CostLedger(p, 1000, 100_000)          # settling happens once
    assert led3.totals["physical_calls"] == 30


def test_old_ledger_without_new_keys_loads(tmp_path):
    import json
    p = tmp_path / "costs.json"
    p.write_text(json.dumps({"created": "x", "caps": {}, "totals": {"physical_calls": 5, "successful_generations": 5,
                 "failed_attempts": 0, "output_tokens": 50, "input_tokens": 5, "wall_time_s": 1.0},
                 "by_run": {}, "stops": []}))
    led = CostLedger(p, 100, 1000)
    assert led.remaining_output_tokens() == 950 and led.totals["interrupted_calls"] == 0


def test_deadline_stops_before_new_chunks_and_resume_finishes(cfg, tmp_path):
    rows = generate_pool(cfg, "pilot", 3)
    store = GenerationStore(tmp_path / "gen.jsonl")
    led = CostLedger(tmp_path / "costs.json", 10_000, 10_000_000)
    factory = lambda: make_backend(cfg)  # noqa: E731
    st = collect(cfg, store, led, "t", "pilot", "base", rows, 8, _spec("base"), factory, log=lambda m: None,
                 deadline=time.time() - 1)
    assert st["status"] == "time_budget" and st["generated"] == 0 and not store.all_records()
    st = collect(cfg, store, led, "t", "pilot", "base", rows, 8, _spec("base"), factory, log=lambda m: None,
                 deadline=time.time() + 600)
    assert st["status"] == "complete" and len(store.latest()) == 24
    assert led.totals["physical_calls"] == 24 and led.data["in_flight"] is None


# ----------------------------------------------------------------------------- parallel lanes
def test_lane_ledgers_share_the_caps(tmp_path):
    from rlvr_audit.cache import CostLedger, combined_costs, lane_ledger_paths
    main = tmp_path / "physical_costs.json"
    pilot = CostLedger(main, 100, 10_000)
    pilot.record("pilot/pilot/base", 10, 10, 0, 1_000, 50, 1.0)
    a_path, b_path = tmp_path / "physical_costs_audit-base.json", tmp_path / "physical_costs_audit-rlvr.json"
    a = CostLedger(a_path, 100, 10_000, peers=[main, a_path, b_path])
    a.record("formal/audit/base", 20, 20, 0, 2_000, 100, 2.0)
    b = CostLedger(b_path, 100, 10_000, peers=[main, *lane_ledger_paths(main)])
    assert b.remaining_generations() == 100 - 10 - 20
    assert b.remaining_output_tokens() == 10_000 - 1_000 - 2_000
    a.begin_chunk("formal/audit/base", 30, 100)          # a peer's unsettled chunk counts at its upper bound
    assert b.remaining_generations() == 100 - 10 - 20 - 30
    assert b.remaining_output_tokens() == 10_000 - 1_000 - 2_000 - 3_000
    assert b.allowance(1_000, 100) == min(40, 4_000 // 100)
    c = combined_costs(main)
    assert c["totals"]["physical_calls"] == 30 and c["totals"]["output_tokens"] == 3_000
    assert combined_costs(main, caps={"max_physical_output_tokens": 7})["caps"] == {"max_physical_output_tokens": 7}
    # a ledger opened under a raised cap records the cap in force
    assert CostLedger(main, 100, 99_999).data["caps"]["max_physical_output_tokens"] == 99_999
    assert set(c["files"]) == {"physical_costs.json", "physical_costs_audit-base.json"}


def test_dir_lock_is_exclusive(tmp_path):
    from rlvr_audit.cache import dir_lock
    lock = tmp_path / ".lock"
    with dir_lock(lock):
        assert lock.exists()
        try:
            os.mkdir(lock)
            raise AssertionError("lock directory should already exist")
        except FileExistsError:
            pass
    assert not lock.exists()
