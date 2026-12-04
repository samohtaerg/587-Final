"""Where does the heterogeneity come from? Split W across a question attribute G
(here: how many numbers a Countdown question has) with the law of total variance:

    W = Var(Delta) = sum_g pi_g W_g                 (within groups)
                   + sum_g pi_g (mu_g - mu)^2       (between groups)

with pi_g the share of questions in group g, mu_g = E[Delta | G=g], W_g = Var(Delta | G=g).

Estimators (given the observed group sizes m_g, pi_g = m_g / m):
  W_g        : the noise-corrected full-count estimator on group g's questions (unbiased);
  mu_g       : mean of d_i = q_hat_i - p_hat_i in group g (unbiased);
  between    : sum_g pi_g (mu_hat_g - mu_hat)^2 - sum_g pi_g (1 - pi_g) s_g^2 / m_g,
               where s_g^2 is the sample variance of d_i in group g. The subtracted term removes
               the upward bias that the sampling error of the group means adds to the plug-in
               value, so the corrected term is unbiased given the group sizes.
Intervals: question-level percentile bootstrap (groups resampled with the questions), approximate.
"""
from __future__ import annotations

import math

import numpy as np

from .estimators import per_question, w_count


def _components(d: np.ndarray, v: np.ndarray, groups: np.ndarray, labels: list) -> dict | None:
    m = len(d)
    pis, mus, wgs, vms = [], [], [], []
    for g in labels:
        idx = groups == g
        mg = int(idx.sum())
        if mg < 2:
            return None
        dg, vg = d[idx], v[idx]
        pis.append(mg / m)
        mus.append(float(dg.mean()))
        wgs.append(float(dg.var(ddof=1) - vg.mean()))
        vms.append(float(dg.var(ddof=1) / mg))
    pis, mus, wgs, vms = map(np.asarray, (pis, mus, wgs, vms))
    mu = float((pis * mus).sum())
    plugin = float((pis * (mus - mu) ** 2).sum())
    bias = float((pis * (1 - pis) * vms).sum())
    between = plugin - bias
    within = float((pis * wgs).sum())
    total_parts = between + within
    return {"pi": pis, "mu": mus, "w_within": wgs, "between_plugin": plugin, "between": between,
            "within": within, "sum_of_parts": total_parts,
            "share_between": between / total_parts if total_parts > 0 else math.nan}


def decompose_w(kB, nB, kR, nR, groups, replicates: int = 1000, alpha: float = 0.05,
                rng: np.random.Generator | None = None) -> dict:
    """Decompose W by the group labels `groups` (one label per question)."""
    kB, nB, kR, nR = (np.asarray(x, dtype=float) for x in (kB, nB, kR, nR))
    groups = np.asarray(groups)
    labels = sorted(set(groups.tolist()))
    p, q, d, v = per_question(kB, nB, kR, nR)
    est = _components(d, v, groups, labels)
    if est is None:
        return {"valid": False, "reason": "every group needs at least 2 questions"}
    total = w_count(kB, nB, kR, nR)

    rng = rng or np.random.default_rng(0)
    m = len(d)
    boots = {"between": [], "within": [], "share_between": [], **{f"w_within_{g}": [] for g in labels},
             **{f"mean_gain_{g}": [] for g in labels}}
    for _ in range(int(replicates)):
        sel = rng.integers(0, m, size=m)
        b = _components(d[sel], v[sel], groups[sel], labels)
        if b is None:
            continue
        boots["between"].append(b["between"])
        boots["within"].append(b["within"])
        boots["share_between"].append(b["share_between"])
        for i, g in enumerate(labels):
            boots[f"w_within_{g}"].append(b["w_within"][i])
            boots[f"mean_gain_{g}"].append(b["mu"][i])

    def ci(key):
        arr = np.asarray([x for x in boots[key] if not math.isnan(x)])
        if len(arr) < 10:
            return None
        lo, hi = np.quantile(arr, [alpha / 2, 1 - alpha / 2])
        return [float(lo), float(hi)]

    per_group = []
    for i, g in enumerate(labels):
        idx = groups == g
        per_group.append({
            "group": g if isinstance(g, (int, float, str)) else str(g),
            "m": int(idx.sum()), "share_of_questions": float(est["pi"][i]),
            "base_accuracy": float(p[idx].mean()), "rlvr_accuracy": float(q[idx].mean()),
            "mean_gain": float(est["mu"][i]), "mean_gain_ci": ci(f"mean_gain_{g}"),
            "w_within": float(est["w_within"][i]), "w_within_ci": ci(f"w_within_{g}"),
        })
    return {
        "valid": True, "groups": per_group, "m": m,
        "w_total": total["w_count_unclipped"],
        "between": est["between"], "between_ci": ci("between"), "between_plugin": est["between_plugin"],
        "within": est["within"], "within_ci": ci("within"),
        "sum_of_parts": est["sum_of_parts"],
        "share_between": est["share_between"], "share_between_ci": ci("share_between"),
        "bootstrap_replicates": int(replicates), "interval_scope": "approximate",
    }
