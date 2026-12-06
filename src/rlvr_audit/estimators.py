"""Estimators of the population heterogeneity W = Var(Delta(X)).

Notation (per independently drawn question i = 1..m):
  n_Bi, n_Ri  rollouts of the base / RLVR model (fixed before any outcome is read)
  p_hat_i, q_hat_i  sample success fractions,  d_i = q_hat_i - p_hat_i
  v_hat_i = q_hat_i(1-q_hat_i)/(n_Ri-1) + p_hat_i(1-p_hat_i)/(n_Bi-1)
            (unbiased for Var(d_i | X_i), the rollout-noise variance)

Full-count estimator (unbiased for the population W):
  W_count = (1/(m-1)) sum (d_i - d_bar)^2  -  (1/m) sum v_hat_i
The fixed-panel variant (target: variance over the m drawn questions themselves) uses
denominator m and correction (1 - 1/m) mean(v_hat) and is stored under other names.

Paired-split estimator: for a pair of independent questions (i, i') and two disjoint
rollout halves of size r each, A_i and B_i are the half-1 / half-2 estimates of the
contrast T_i = Delta(X_i) - Delta(X_i'); U_i = A_i B_i / 2 has E[U_i] = W.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


def _arr(x) -> np.ndarray:
    return np.asarray(x, dtype=float)


def per_question(kB, nB, kR, nR) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    kB, nB, kR, nR = _arr(kB), _arr(nB), _arr(kR), _arr(nR)
    if kB.shape != nB.shape or kR.shape != nR.shape or kB.shape != kR.shape:
        raise ValueError("count arrays must have equal shape")
    if np.any(nB < 2) or np.any(nR < 2):
        raise ValueError("every question needs at least 2 rollouts per model")
    if np.any((kB < 0) | (kB > nB) | (kR < 0) | (kR > nR)):
        raise ValueError("counts out of range")
    p = kB / nB
    q = kR / nR
    d = q - p
    v = q * (1.0 - q) / (nR - 1.0) + p * (1.0 - p) / (nB - 1.0)
    return p, q, d, v


def w_count(kB, nB, kR, nR) -> dict:
    """Population-W estimate plus its components (unclipped; it can be negative)."""
    m = len(np.atleast_1d(kB))
    if m < 2:
        return {"m": m, "valid": False, "reason": "m < 2", "mean_gain": math.nan,
                "naive_variance": math.nan, "noise_correction": math.nan,
                "w_count_unclipped": math.nan, "w_count_sqrt_display": math.nan}
    _, _, d, v = per_question(kB, nB, kR, nR)
    naive = float(np.var(d, ddof=1))
    corr = float(np.mean(v))
    w = naive - corr
    return {
        "m": m,
        "valid": True,
        "reason": None,
        "mean_gain": float(np.mean(d)),
        "naive_variance": naive,
        "noise_correction": corr,
        "w_count_unclipped": w,
        "w_count_sqrt_display": math.sqrt(max(w, 0.0)),  # display only
    }


def w_fixed_panel(kB, nB, kR, nR) -> dict:
    """Finite-population variance over the m drawn questions (fixed-panel target)."""
    m = len(np.atleast_1d(kB))
    if m < 2:
        return {"fixed_panel_valid": False}
    _, _, d, v = per_question(kB, nB, kR, nR)
    naive = float(np.var(d, ddof=0))
    corr = float((1.0 - 1.0 / m) * np.mean(v))
    return {
        "fixed_panel_valid": True,
        "fixed_panel_naive_variance": naive,
        "fixed_panel_noise_correction": corr,
        "fixed_panel_w_unclipped": naive - corr,
    }


def w_count_bootstrap(kB, nB, kR, nR, strata, replicates: int, rng: np.random.Generator) -> np.ndarray:
    """Question-level bootstrap of W_count, resampling within each stratum (e.g. depth
    scale) and keeping stratum sizes fixed. Rollouts of one question stay together."""
    _, _, d, v = per_question(kB, nB, kR, nR)
    strata = np.asarray(strata)
    cols = []
    for s in np.unique(strata):
        idx = np.flatnonzero(strata == s)
        cols.append(idx[rng.integers(0, len(idx), size=(replicates, len(idx)))])
    sel = np.concatenate(cols, axis=1)
    D, V = d[sel], v[sel]
    return D.var(axis=1, ddof=1) - V.mean(axis=1)


# ----------------------------------------------------------------------------- paired split
def pair_products(diff_h1_a, diff_h1_b, diff_h2_a, diff_h2_b) -> np.ndarray:
    """U = A*B/2 with A = d1(a) - d1(b) and B = d2(a) - d2(b), where d_h(x) = q_hat - p_hat of
    question x computed on rollout half h."""
    A = _arr(diff_h1_a) - _arr(diff_h1_b)
    B = _arr(diff_h2_a) - _arr(diff_h2_b)
    return A * B / 2.0


def split_halves(correct: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """correct: (n,) 0/1 in the pre-specified rollout order. First n/2 vs last n/2."""
    n = len(correct)
    if n % 2 or n < 2:
        raise ValueError("paired split needs an even number of rollouts >= 2")
    r = n // 2
    return correct[:r], correct[r:]


def w_pair(U) -> dict:
    U = _arr(U)
    M = len(U)
    if M < 1:
        return {"n_pairs": 0, "w_pair_unclipped": math.nan}
    return {"n_pairs": M, "w_pair_unclipped": float(U.mean())}


def w_pair_bootstrap(U, strata, replicates: int, rng: np.random.Generator) -> np.ndarray:
    U = _arr(U)
    strata = np.asarray(strata)
    cols = []
    for s in np.unique(strata):
        idx = np.flatnonzero(strata == s)
        cols.append(idx[rng.integers(0, len(idx), size=(replicates, len(idx)))])
    sel = np.concatenate(cols, axis=1)
    return U[sel].mean(axis=1)


# ----------------------------------------------------------------------------- intervals & labels
@dataclass
class Interval:
    low: float
    high: float
    method: str
    scope: str            # "finite_sample_conservative" | "approximate"
    inconsistent: bool = False
    note: str | None = None


def percentile_interval(boot: np.ndarray, alpha: float, method: str) -> Interval:
    boot = np.asarray(boot, dtype=float)
    lo, hi = np.quantile(boot, [alpha / 2.0, 1.0 - alpha / 2.0])
    return Interval(float(lo), float(hi), method, "approximate")


def hoeffding_pair_interval(U, alpha: float) -> Interval:
    """U_i in [-2, 2] (range 4): mean +- 4 sqrt(log(2/alpha) / (2M)), intersected with [0, 1].
    Valid with different pre-specified depths per pair; usually very wide."""
    U = _arr(U)
    M = len(U)
    if M < 1:
        return Interval(0.0, 1.0, "conservative_pair_interval", "finite_sample_conservative", True, "no pairs")
    half = 4.0 * math.sqrt(math.log(2.0 / alpha) / (2.0 * M))
    lo, hi = float(U.mean()) - half, float(U.mean()) + half
    lo2, hi2 = max(lo, 0.0), min(hi, 1.0)
    if lo2 > hi2:
        return Interval(0.0, 1.0, "conservative_pair_interval", "finite_sample_conservative", True,
                        f"empty intersection with [0,1] (raw [{lo:.4f},{hi:.4f}])")
    return Interval(lo2, hi2, "conservative_pair_interval", "finite_sample_conservative")


def decision_label(low: float, high: float, epsilon: float, scope: str, partial: bool = False) -> str:
    small, big = epsilon ** 2 / 4.0, epsilon ** 2
    if scope == "finite_sample_conservative":
        if partial:
            return "not_certified_partial_run"
        if high <= small:
            return "certified_small"
        if low >= big:
            return "certified_substantial"
        return "unresolved"
    if high <= small:
        return "approximate_small"
    if low >= big:
        return "approximate_substantial"
    return "unresolved"
