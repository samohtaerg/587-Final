"""Offline replay of sampling designs on a fully collected rollout bank.

A design only ever sees record_ids (in a seed-determined random order) and must submit
its complete request list - (record_id, depth) per question - in ONE call before any
correctness, length or reference information is revealed. The access object enforces:
  * only the bank's own pool is reachable (the reference pool is never loaded here),
  * no record appears twice (across pairs or scales) within one design run,
  * every generation record is consumed at most once,
  * the logical budget (2 models x depth per question) is never exceeded.
Different designs in the same replay share the question order and rollout orders, which
makes them paired comparisons; each design separately obeys its own budget.

The many replays all reuse ONE collected bank: they describe conditional variability
given that bank, not independent LLM experiments.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np
import pandas as pd

from .allocation import Allocation, design_allocations
from .common import stable_int
from .estimators import (Interval, decision_label, hoeffding_pair_interval, pair_products,
                         percentile_interval, w_count, w_count_bootstrap, w_fixed_panel, w_pair,
                         w_pair_bootstrap)
from .tail_bounds import ScaleObservation, tail_interval

ARMS = ("base", "rlvr")


class AccessViolation(RuntimeError):
    pass


class IncompleteBankError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- bank
@dataclass
class Arm:
    correct: np.ndarray        # (Q, D) int8, rollout-index order
    tokens: np.ndarray         # (Q, D) int64 output tokens
    source_role: str           # model role the generations came from
    source_index: np.ndarray   # (Q, D) rollout_index in the source model's records


class RolloutBank:
    def __init__(self, pool: str, record_ids: list[str], arms: dict[str, Arm], label: str,
                 completeness: dict | None = None):
        if set(arms) != set(ARMS):
            raise ValueError("bank needs exactly the arms 'base' and 'rlvr'")
        shapes = {a.correct.shape for a in arms.values()}
        if len(shapes) != 1:
            raise ValueError(f"arm shapes differ: {shapes}")
        self.pool = pool
        self.record_ids = list(record_ids)
        self.arms = arms
        self.label = label
        self.depth = arms["base"].correct.shape[1]
        self.completeness = completeness or {}
        self._row = {rid: i for i, rid in enumerate(self.record_ids)}

    def row(self, record_id: str) -> int:
        try:
            return self._row[record_id]
        except KeyError:
            raise AccessViolation(f"record {record_id!r} is not in the {self.pool!r} bank") from None

    @classmethod
    def from_scores(cls, scores: pd.DataFrame, pool: str, depth: int, record_order: list[str],
                    partial: bool = False, label: str | None = None) -> "RolloutBank":
        """Build from scored generations. `record_order` is the pre-specified question order.
        Full mode requires every request complete; partial mode keeps the longest complete
        prefix in that order (descriptive analysis only)."""
        df = scores[(scores["pool"] == pool) & (scores["status"] == "ok") & scores["correct"].notna()]
        dup = df.duplicated(["record_id", "model_role", "rollout_index"])
        if dup.any():
            raise IncompleteBankError(f"duplicate scored generations in pool {pool}: {int(dup.sum())}")
        df = df[df["rollout_index"] < depth]
        mats = {}
        for role in ARMS:
            sub = df[df["model_role"] == role]
            corr = sub.pivot(index="record_id", columns="rollout_index", values="correct")
            tok = sub.pivot(index="record_id", columns="rollout_index", values="output_tokens")
            corr = corr.reindex(index=record_order, columns=range(depth))
            tok = tok.reindex(index=record_order, columns=range(depth))
            mats[role] = (corr, tok)
        complete = np.ones(len(record_order), dtype=bool)
        for role in ARMS:
            complete &= mats[role][0].notna().all(axis=1).to_numpy()
        n_complete = int(complete.sum())
        prefix = int(np.argmin(complete)) if not complete.all() else len(record_order)
        info = {"pool": pool, "records_planned": len(record_order), "records_complete": n_complete,
                "complete_prefix_length": prefix, "partial_mode": partial,
                "missing_requests": int(sum(m[0].isna().to_numpy().sum() for m in mats.values()))}
        if not partial and n_complete < len(record_order):
            raise IncompleteBankError(
                f"pool {pool}: {len(record_order) - n_complete} of {len(record_order)} records are incomplete "
                f"({info['missing_requests']} missing requests). Finish collection, or use --partial for a "
                f"descriptive analysis of the complete prefix.")
        keep = record_order[:prefix] if partial else record_order
        arms = {}
        for role in ARMS:
            corr, tok = mats[role]
            c = corr.loc[keep].to_numpy(dtype=np.int8)
            t = tok.loc[keep].to_numpy(dtype=np.int64)
            idx = np.tile(np.arange(depth), (len(keep), 1))
            arms[role] = Arm(c, t, role, idx)
        return cls(pool, keep, arms, label or pool, info)


def control_bank(bank: RolloutBank, role: str, seed: int) -> RolloutBank:
    """Same-checkpoint null control: split each question's D rollouts of ONE model into two
    disjoint random halves A/B (D/2 each) and treat them as the two arms (true W = 0)."""
    src = bank.arms[role]
    D = bank.depth
    if D % 2:
        raise ValueError("control needs an even bank depth")
    h = D // 2
    ca, cb, ta, tb, ia, ib = [], [], [], [], [], []
    for row, rid in enumerate(bank.record_ids):
        perm = np.random.default_rng(stable_int(seed, "control_split", role, rid)).permutation(D)
        A, B = np.sort(perm[:h]), np.sort(perm[h:])
        if set(src.source_index[row, A]) & set(src.source_index[row, B]):
            raise AssertionError("control arms share a generation record")
        ca.append(src.correct[row, A]); cb.append(src.correct[row, B])
        ta.append(src.tokens[row, A]); tb.append(src.tokens[row, B])
        ia.append(src.source_index[row, A]); ib.append(src.source_index[row, B])
    arms = {"base": Arm(np.array(ca), np.array(ta), role, np.array(ia)),
            "rlvr": Arm(np.array(cb), np.array(tb), role, np.array(ib))}
    return RolloutBank(bank.pool, bank.record_ids, arms, f"control_{role}", dict(bank.completeness))


# ----------------------------------------------------------------------------- restricted access
@dataclass(frozen=True)
class QuestionRequest:
    record_id: str
    depth: int
    scale: int
    pair_id: int
    position: int


@dataclass
class QuestionData:
    record_id: str
    depth: int
    scale: int
    pair_id: int
    position: int
    correct: dict          # arm -> (depth,) int8 in replay rollout order
    output_tokens: int


def rollout_order(replay_seed: int, record_id: str, arm: str, depth: int) -> np.ndarray:
    return np.random.default_rng(stable_int(replay_seed, "rollout_order", record_id, arm)).permutation(depth)


class BudgetedAccess:
    def __init__(self, bank: RolloutBank, budget: int, replay_seed: int):
        self._bank = bank
        self.budget = int(budget)
        self.replay_seed = int(replay_seed)
        self._used = False
        perm = np.random.default_rng(stable_int(replay_seed, "question_order")).permutation(len(bank.record_ids))
        self._order = [bank.record_ids[i] for i in perm]
        self.consumption: list[dict] = []
        self.cost = 0

    @property
    def pool_size(self) -> int:
        return len(self._order)

    @property
    def pool_depth(self) -> int:
        return self._bank.depth

    def candidate_record_ids(self) -> list[str]:
        return list(self._order)

    def fetch(self, requests: list[QuestionRequest]) -> list[QuestionData]:
        if self._used:
            raise AccessViolation("a design may submit its request list only once")
        self._used = True
        seen, cost = set(), 0
        for rq in requests:
            if rq.record_id in seen:
                raise AccessViolation(f"record {rq.record_id} requested twice in one design run")
            seen.add(rq.record_id)
            self._bank.row(rq.record_id)
            if rq.depth < 1 or rq.depth > self._bank.depth:
                raise AccessViolation(f"depth {rq.depth} not available (bank depth {self._bank.depth})")
            cost += 2 * rq.depth
        if cost > self.budget:
            raise AccessViolation(f"requested {cost} generations exceeds budget {self.budget}")
        self.cost = cost
        out = []
        for rq in requests:
            row = self._bank.row(rq.record_id)
            corr, toks = {}, 0
            for arm in ARMS:
                a = self._bank.arms[arm]
                sel = rollout_order(self.replay_seed, rq.record_id, arm, self._bank.depth)[:rq.depth]
                corr[arm] = a.correct[row, sel].copy()
                toks += int(a.tokens[row, sel].sum())
                src_idx = a.source_index[row, sel]
                mask = 0
                for i in src_idx:
                    mask |= 1 << int(i)
                self.consumption.append({"record_id": rq.record_id, "arm": arm, "source_role": a.source_role,
                                         "scale": rq.scale, "pair_id": rq.pair_id, "n_rollouts": int(len(sel)),
                                         "source_rollout_mask_hex": format(mask, "x")})
            out.append(QuestionData(rq.record_id, rq.depth, rq.scale, rq.pair_id, rq.position, corr, toks))
        return out

    def isolation_ok(self) -> bool:
        keys = [(c["record_id"], c["arm"]) for c in self.consumption]
        sources: dict[tuple, int] = {}
        for c in self.consumption:
            key = (c["record_id"], c["source_role"])
            m = int(c["source_rollout_mask_hex"], 16)
            if sources.get(key, 0) & m:
                return False  # the same generation record consumed twice
            sources[key] = sources.get(key, 0) | m
        return len(keys) == len(set(keys)) and sum(c["n_rollouts"] for c in self.consumption) == self.cost


def plan_requests(alloc: Allocation, candidate_ids: list[str]) -> list[QuestionRequest]:
    """Uses only record ids: consecutive candidates form pairs; scales take consecutive blocks."""
    reqs, cursor, pair_id = [], 0, 0
    for sc in alloc.scales:
        for _ in range(sc.n_pairs):
            a, b = candidate_ids[cursor], candidate_ids[cursor + 1]
            cursor += 2
            reqs.append(QuestionRequest(a, sc.depth, sc.scale, pair_id, 0))
            reqs.append(QuestionRequest(b, sc.depth, sc.scale, pair_id, 1))
            pair_id += 1
    return reqs


# ----------------------------------------------------------------------------- evaluation
def _abs_exceeds(t_times_n: int, depth: int, threshold: float) -> bool:
    """|T_hat| > a evaluated exactly: T_hat * n is an integer for a pair at common depth n."""
    return Fraction(abs(t_times_n), depth) > Fraction(str(threshold))


def evaluate(data: list[QuestionData], alloc: Allocation, cfg: dict, boot_seed: int,
             partial: bool = False, tail_thresholds: list[float] | None = None) -> dict:
    alpha = float(cfg["experiment"]["alpha"])
    eps = float(cfg["experiment"]["epsilon_primary"])
    eps_sens = [float(e) for e in cfg["experiment"].get("epsilon_sensitivity", [])]
    R = int(cfg["replay"]["bootstrap_replicates"])
    min_units = int(cfg["replay"].get("small_sample_units", 20))
    rng = np.random.default_rng(boot_seed)

    kB = np.array([q.correct["base"].sum() for q in data], dtype=float)
    kR = np.array([q.correct["rlvr"].sum() for q in data], dtype=float)
    n = np.array([q.depth for q in data], dtype=float)
    scale_q = np.array([q.scale for q in data])
    est = w_count(kB, n, kR, n)
    est.update(w_fixed_panel(kB, n, kR, n))

    # paired split
    by_pair: dict[int, dict[int, QuestionData]] = {}
    for q in data:
        by_pair.setdefault(q.pair_id, {})[q.position] = q
    U, scale_p, tail_stats = [], [], {}
    for pid in sorted(by_pair):
        a, b = by_pair[pid][0], by_pair[pid][1]
        r = a.depth // 2

        def half_diff(q, sl):
            return q.correct["rlvr"][sl].mean() - q.correct["base"][sl].mean()

        h1, h2 = slice(0, r), slice(r, 2 * r)
        U.append(pair_products(half_diff(a, h1), half_diff(b, h1), half_diff(a, h2), half_diff(b, h2)).item())
        scale_p.append(a.scale)
        if tail_thresholds is not None:
            t_int = (int(a.correct["rlvr"].sum()) - int(a.correct["base"].sum())) - \
                    (int(b.correct["rlvr"].sum()) - int(b.correct["base"].sum()))
            st = tail_stats.setdefault(a.scale, {"K": 0, "M": 0, "depth": a.depth})
            st["M"] += 1
            st["K"] += int(_abs_exceeds(t_int, a.depth, tail_thresholds[a.scale]))
    U = np.array(U)
    scale_p = np.array(scale_p)
    est.update(w_pair(U))

    q_per_scale = [int((scale_q == s).sum()) for s in np.unique(scale_q)]
    p_per_scale = [int((scale_p == s).sum()) for s in np.unique(scale_p)]
    intervals: list[tuple[str, Interval, bool, dict]] = []
    if est["valid"]:
        bc = w_count_bootstrap(kB, n, kR, n, scale_q, R, rng)
        intervals.append(("count", percentile_interval(bc, alpha, "bootstrap_count_approx"),
                          min(q_per_scale) < min_units, {}))
    if len(U):
        bp = w_pair_bootstrap(U, scale_p, R, rng)
        intervals.append(("pair", percentile_interval(bp, alpha, "bootstrap_pair_approx"),
                          min(p_per_scale) < min_units, {}))
        intervals.append(("pair", hoeffding_pair_interval(U, alpha), False, {}))
    if tail_thresholds is not None:
        scales = [ScaleObservation(tail_thresholds[s], tail_stats[s]["depth"], tail_stats[s]["K"], tail_stats[s]["M"])
                  for s in sorted(tail_stats)]
        ti = tail_interval(scales, cfg["multiscale"]["h_grid"], alpha)
        iv = Interval(ti.low, ti.high, ti.method, ti.scope, ti.inconsistent,
                      ti.diagnostics.get("reason"))
        extra = {"tail_counts": [{"scale": s, "K": tail_stats[s]["K"], "M": tail_stats[s]["M"],
                                  "depth": tail_stats[s]["depth"], "threshold": tail_thresholds[s]}
                                 for s in sorted(tail_stats)]}
        intervals.append(("none", iv, min(p_per_scale) < min_units, extra))

    rows = []
    for estimator, iv, small, extra in intervals:
        rows.append({
            "estimator": estimator,
            "interval_method": iv.method,
            "interval_scope": iv.scope,
            "interval_low": iv.low,
            "interval_high": iv.high,
            "inconsistent_flag": iv.inconsistent,
            "interval_note": iv.note,
            "epsilon": eps,
            "decision_label": decision_label(iv.low, iv.high, eps, iv.scope, partial),
            "decision_labels_sensitivity": json.dumps(
                {str(e): decision_label(iv.low, iv.high, e, iv.scope, partial) for e in eps_sens}),
            "small_sample_flag": bool(small),
            "tail_counts": json.dumps(extra.get("tail_counts")) if extra else None,
        })
    return {"estimates": est, "interval_rows": rows,
            "consumed_output_tokens": int(sum(q.output_tokens for q in data))}


# ----------------------------------------------------------------------------- runners
def _base_row(replay_id, seed, alloc: Allocation, bank: RolloutBank, mode: str) -> dict:
    s = alloc.summary()
    return {
        "replay_id": replay_id, "seed": seed, "design": alloc.design,
        "budget_requested": alloc.budget_requested, "budget_used": alloc.budget_used,
        "unused_budget": alloc.unused_budget, "feasible": alloc.feasible,
        "infeasible_reason": alloc.infeasible_reason, "n_questions": alloc.n_questions,
        "n_pairs": alloc.n_pairs, "depths": json.dumps(alloc.depths),
        "allocation_by_scale": json.dumps(s["allocation_by_scale"]),
        "data_pool": bank.pool, "bank_label": bank.label, "analysis_mode": mode,
    }


def run_replays(bank: RolloutBank, cfg: dict, repeats: int, control: bool = False,
                partial: bool = False, progress=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    master = int(cfg["experiment"]["master_seed"])
    mode = "partial_descriptive" if partial else "full"
    rows, consumption = [], []
    thresholds = list(cfg["multiscale"]["thresholds"])
    for replay_id in range(repeats):
        seed = stable_int(master, "replay", bank.label, replay_id)
        for B in cfg["replay"]["budgets"]:
            for alloc in design_allocations(cfg, len(bank.record_ids), bank.depth, int(B), control=control):
                base = _base_row(replay_id, seed, alloc, bank, mode)
                if not alloc.feasible:
                    rows.append({**base, "interval_method": None, "isolation_ok": None})
                    continue
                access = BudgetedAccess(bank, int(B), seed)
                requests = plan_requests(alloc, access.candidate_record_ids())
                data = access.fetch(requests)
                is_multi = alloc.design.startswith("multidepth")
                res = evaluate(data, alloc, cfg, stable_int(seed, "bootstrap", alloc.design, B), partial,
                               tail_thresholds=thresholds if is_multi else None)
                ok = access.isolation_ok() and access.cost == alloc.budget_used
                est = res["estimates"]
                common = {**base, "consumed_output_tokens": res["consumed_output_tokens"],
                          "mean_gain": est["mean_gain"], "naive_variance": est["naive_variance"],
                          "noise_correction": est["noise_correction"],
                          "w_count_unclipped": est["w_count_unclipped"],
                          "w_pair_unclipped": est["w_pair_unclipped"],
                          "fixed_panel_w_unclipped": est.get("fixed_panel_w_unclipped"),
                          "isolation_ok": ok}
                for ir in res["interval_rows"]:
                    rows.append({**common, **ir})
                for c in access.consumption:
                    consumption.append({"replay_id": replay_id, "bank_label": bank.label, "design": alloc.design,
                                        "budget_requested": int(B), **c})
        if progress:
            progress(replay_id + 1, repeats)
    return pd.DataFrame(rows), pd.DataFrame(consumption)


def analyze_full_bank(bank: RolloutBank, cfg: dict, seed_label: str, partial: bool = False) -> dict:
    """All rollouts of every question (used for the independent reference pool and for a
    descriptive full-audit-bank summary). Pairs = consecutive records in the pre-specified
    order; split halves = first D/2 vs last D/2 rollout indices."""
    alpha = float(cfg["experiment"]["alpha"])
    eps = float(cfg["experiment"]["epsilon_primary"])
    R = int(cfg["replay"]["bootstrap_replicates"])
    min_units = int(cfg["replay"].get("small_sample_units", 20))
    rng = np.random.default_rng(stable_int(cfg["experiment"]["master_seed"], "full_bank_bootstrap", seed_label))
    D = bank.depth
    cB, cR = bank.arms["base"].correct.astype(float), bank.arms["rlvr"].correct.astype(float)
    kB, kR = cB.sum(1), cR.sum(1)
    n = np.full(len(kB), D, dtype=float)
    est = w_count(kB, n, kR, n)
    est.update(w_fixed_panel(kB, n, kR, n))
    p, q = kB / D, kR / D
    d = q - p
    v = q * (1 - q) / (D - 1) + p * (1 - p) / (D - 1)
    out = {"label": seed_label, "pool": bank.pool, "depth": D, "n_questions": len(kB),
           "completeness": bank.completeness, "analysis_mode": "partial_descriptive" if partial else "full",
           "estimates": est, "per_question": {"record_id": bank.record_ids, "p_hat": p.tolist(),
                                              "q_hat": q.tolist(), "d": d.tolist(), "v_hat": v.tolist()}}
    if est["valid"]:
        bc = w_count_bootstrap(kB, n, kR, n, np.zeros(len(kB)), R, rng)
        iv = percentile_interval(bc, alpha, "bootstrap_count_approx")
        out["bootstrap_count"] = {"low": iv.low, "high": iv.high, "scope": "approximate",
                                  "replicates": R, "unit": "question",
                                  "label": decision_label(iv.low, iv.high, eps, "approximate"),
                                  "small_sample_flag": len(kB) < min_units,
                                  "labels_sensitivity": {str(e): decision_label(iv.low, iv.high, e, "approximate")
                                                         for e in cfg["experiment"]["epsilon_sensitivity"]}}
    m2 = (len(kB) // 2) * 2
    if m2 >= 2 and D % 2 == 0:
        r = D // 2
        d1 = cR[:, :r].mean(1) - cB[:, :r].mean(1)
        d2 = cR[:, r:].mean(1) - cB[:, r:].mean(1)
        U = pair_products(d1[0:m2:2], d1[1:m2:2], d2[0:m2:2], d2[1:m2:2])
        est_p = w_pair(U)
        bp = w_pair_bootstrap(U, np.zeros(len(U)), R, rng)
        ivb = percentile_interval(bp, alpha, "bootstrap_pair_approx")
        ivh = hoeffding_pair_interval(U, alpha)
        out["paired_check"] = {
            **est_p,
            "bootstrap_pair": {"low": ivb.low, "high": ivb.high, "scope": "approximate", "unit": "pair",
                               "label": decision_label(ivb.low, ivb.high, eps, "approximate"),
                               "small_sample_flag": len(U) < min_units},
            "conservative_pair_interval": {"low": ivh.low, "high": ivh.high, "inconsistent": ivh.inconsistent,
                                           "scope": "finite_sample_conservative",
                                           "label": decision_label(ivh.low, ivh.high, eps,
                                                                   "finite_sample_conservative", partial)},
            "unpaired_last_record": len(kB) % 2 == 1,
        }
    return out
