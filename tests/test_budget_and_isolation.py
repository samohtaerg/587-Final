import numpy as np
import pandas as pd
import pytest

from rlvr_audit.allocation import multidepth_allocation, pair_cost, uniform_allocation
from rlvr_audit.replay import (AccessViolation, Arm, BudgetedAccess, IncompleteBankError, QuestionRequest,
                               RolloutBank, control_bank, plan_requests)


def test_pair_cost_is_four_n():
    assert pair_cost(8) == 32


@pytest.mark.parametrize("B,n,M", [(256, 4, 16), (256, 8, 8), (256, 32, 2), (2048, 4, 128), (2048, 32, 16)])
def test_uniform_pair_counts(B, n, M):
    a = uniform_allocation(B, n, pool_questions=256, pool_depth=32)
    assert a.feasible and a.n_pairs == M and a.budget_used == 4 * n * M <= B


def test_uniform_capacity_and_depth_infeasibility():
    assert not uniform_allocation(4096, 4, 256, 32).feasible          # needs 512 questions
    assert not uniform_allocation(1024, 64, 256, 32).feasible         # deeper than the bank
    assert not uniform_allocation(100, 32, 256, 32).feasible          # budget below one pair


def test_multidepth_default_budgets():
    a = multidepth_allocation(256, [32, 8, 4], [0.1, 0.2, 0.4], 256, 32)
    assert not a.feasible and "M_j = 0" in a.infeasible_reason
    b = multidepth_allocation(512, [32, 8, 4], [0.1, 0.2, 0.4], 256, 32)
    assert b.feasible and [s.n_pairs for s in b.scales] == [1, 5, 10]
    assert b.budget_used == 4 * (32 * 1 + 8 * 5 + 4 * 10) == 448 and b.unused_budget == 64
    c = multidepth_allocation(2048, [32, 8, 4], [0.1, 0.2, 0.4], 256, 32)
    assert [s.n_pairs for s in c.scales] == [5, 21, 42] and c.n_questions == 136


def _bank(Q=40, D=32, pool="audit", seed=0):
    rng = np.random.default_rng(seed)
    arms = {r: Arm(rng.integers(0, 2, (Q, D)).astype(np.int8), rng.integers(10, 100, (Q, D)),
                   r, np.tile(np.arange(D), (Q, 1))) for r in ("base", "rlvr")}
    return RolloutBank(pool, [f"{pool}-{i:05d}" for i in range(Q)], arms, pool)


def test_access_enforces_budget_single_submission_and_no_reuse():
    bank = _bank()
    acc = BudgetedAccess(bank, 512, replay_seed=1)
    ids = acc.candidate_record_ids()
    alloc = multidepth_allocation(512, [32, 8, 4], [0.1, 0.2, 0.4], len(ids), 32)
    reqs = plan_requests(alloc, ids)
    assert len({r.record_id for r in reqs}) == len(reqs)       # no record in two pairs/scales
    data = acc.fetch(reqs)
    assert acc.cost == alloc.budget_used and acc.isolation_ok()
    assert all(len(q.correct["base"]) == q.depth for q in data)
    with pytest.raises(AccessViolation):
        acc.fetch(reqs)                                        # one submission only


def test_access_rejects_duplicates_overbudget_and_foreign_pool():
    bank = _bank()
    acc = BudgetedAccess(bank, 64, replay_seed=2)
    ids = acc.candidate_record_ids()
    with pytest.raises(AccessViolation):
        acc.fetch([QuestionRequest(ids[0], 4, 0, 0, 0), QuestionRequest(ids[0], 4, 0, 0, 1)])
    with pytest.raises(AccessViolation):
        BudgetedAccess(bank, 64, 3).fetch([QuestionRequest(i, 32, 0, k, 0) for k, i in enumerate(ids[:2])])
    with pytest.raises(AccessViolation):
        BudgetedAccess(bank, 64, 4).fetch([QuestionRequest("reference-00000", 4, 0, 0, 0)])


def test_reference_pool_is_not_reachable_from_audit_bank():
    scores = []
    for pool, Q, D in (("audit", 4, 4), ("reference", 4, 8)):
        for i in range(Q):
            for role in ("base", "rlvr"):
                for k in range(D):
                    scores.append({"pool": pool, "record_id": f"{pool}-{i:05d}", "model_role": role,
                                   "rollout_index": k, "correct": 1.0, "output_tokens": 5, "status": "ok"})
    df = pd.DataFrame(scores)
    bank = RolloutBank.from_scores(df, "audit", 4, [f"audit-{i:05d}" for i in range(4)])
    assert all(r.startswith("audit-") for r in bank.record_ids)
    with pytest.raises(AccessViolation):
        bank.row("reference-00000")


def test_incomplete_bank_requires_partial_mode_and_uses_prefix():
    rows = []
    for i in range(4):
        for role in ("base", "rlvr"):
            for k in range(4):
                if i == 2 and role == "rlvr" and k == 3:
                    continue  # one missing request (e.g. failed after retries)
                rows.append({"pool": "audit", "record_id": f"audit-{i:05d}", "model_role": role,
                             "rollout_index": k, "correct": 0.0, "output_tokens": 5, "status": "ok"})
    df = pd.DataFrame(rows)
    order = [f"audit-{i:05d}" for i in range(4)]
    with pytest.raises(IncompleteBankError):
        RolloutBank.from_scores(df, "audit", 4, order)
    bank = RolloutBank.from_scores(df, "audit", 4, order, partial=True)
    assert bank.record_ids == order[:2]          # prefix stops at the first incomplete record


def test_failed_requests_are_missing_not_wrong():
    rows = [{"pool": "audit", "record_id": "audit-00000", "model_role": r, "rollout_index": k,
             "correct": None if (r == "rlvr" and k == 0) else 1.0, "output_tokens": 5,
             "status": "failed" if (r == "rlvr" and k == 0) else "ok"} for r in ("base", "rlvr") for k in range(2)]
    rows += [{"pool": "audit", "record_id": "audit-00001", "model_role": r, "rollout_index": k, "correct": 1.0,
              "output_tokens": 5, "status": "ok"} for r in ("base", "rlvr") for k in range(2)]
    with pytest.raises(IncompleteBankError):
        RolloutBank.from_scores(pd.DataFrame(rows), "audit", 2, ["audit-00000", "audit-00001"])


def test_control_arms_never_share_a_generation_record():
    bank = _bank(Q=30, D=32)
    cb = control_bank(bank, "rlvr", seed=7)
    assert cb.depth == 16
    for row in range(len(cb.record_ids)):
        a = set(cb.arms["base"].source_index[row])
        b = set(cb.arms["rlvr"].source_index[row])
        assert not (a & b) and len(a | b) == 32
    acc = BudgetedAccess(cb, 1024, 5)
    alloc = uniform_allocation(1024, 16, len(cb.record_ids), cb.depth)
    acc.fetch(plan_requests(alloc, acc.candidate_record_ids()))
    assert acc.isolation_ok()
