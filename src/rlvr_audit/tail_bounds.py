"""Conservative tail-based interval for W (no point estimate is produced).

For scale j (threshold a_j, depth n_j per question per model, M_j pairs):
  Z_ij = 1{|T_hat_ij| > a_j},  K_j = sum_i Z_ij,  z_j = P(|T_hat_j| > a_j)
  [l_j, u_j] = two-sided Clopper-Pearson interval for z_j at level alpha / J
  beta_j(h)  = min(1, 2 exp(-n_j h^2 / 2)) >= P(|T_hat_j - T| > h)   (4 proportions)
With A(t) = P(|T| > t) (non-increasing):
  A(a_j - h) >= l_j - beta_j(h),     A(a_j + h) <= u_j + beta_j(h)
for every pre-specified h simultaneously on the CP event. The monotone envelopes
  L(t) = max(0, {l_j - beta_j(h) : t <= a_j - h}),  U(t) = min(1, {u_j + beta_j(h) : t >= a_j + h})
are integrated exactly: W = 1/2 E[T^2] = 1/2 int_0^2 2t A(t) dt, so a constant c on
[s, t] contributes c (t^2 - s^2) / 2.
Breakpoints outside [0, 2] are used by their definition (never clipped into range).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from scipy.stats import beta as beta_dist

T_MAX = 2.0


def clopper_pearson(K: int, M: int, alpha: float) -> tuple[float, float]:
    if M <= 0:
        raise ValueError("Clopper-Pearson needs M >= 1")
    if not 0 <= K <= M:
        raise ValueError("K out of range")
    lo = 0.0 if K == 0 else float(beta_dist.ppf(alpha / 2.0, K, M - K + 1))
    hi = 1.0 if K == M else float(beta_dist.ppf(1.0 - alpha / 2.0, K + 1, M - K))
    return lo, hi


def beta_bound(n: int, h: float) -> float:
    if h <= 0:
        raise ValueError("h must be > 0")
    return min(1.0, 2.0 * math.exp(-n * h * h / 2.0))


@dataclass
class ScaleObservation:
    threshold: float
    depth: int
    K: int
    M: int


@dataclass
class TailInterval:
    low: float
    high: float
    inconsistent: bool
    diagnostics: dict = field(default_factory=dict)
    method: str = "tail_multiscale"
    scope: str = "finite_sample_conservative"
    point_estimate: None = None  # deliberately absent: the true tail is unknown


def _constraints(scales, h_grid, alpha, cp_override=None):
    J = len(scales)
    lower, upper, per_scale = [], [], []
    for j, s in enumerate(scales):
        if cp_override is not None:
            l, u = cp_override[j]
        else:
            l, u = clopper_pearson(s.K, s.M, alpha / J)
        per_scale.append({"scale": j, "threshold": s.threshold, "depth": s.depth, "K": s.K, "M": s.M,
                          "cp_low": l, "cp_high": u, "alpha_per_scale": alpha / J})
        for h in h_grid:
            b = beta_bound(s.depth, h)
            lower.append((s.threshold - h, max(0.0, l - b)))
            upper.append((s.threshold + h, min(1.0, u + b)))
    return lower, upper, per_scale


def envelopes(lower, upper, t: float) -> tuple[float, float]:
    L = max([0.0] + [c for b, c in lower if t <= b])
    U = min([1.0] + [c for b, c in upper if t >= b])
    return L, U


def integrate(lower, upper) -> tuple[float, float, list[dict], bool]:
    cuts = {0.0, T_MAX}
    cuts.update(b for b, _ in lower if 0.0 < b < T_MAX)
    cuts.update(b for b, _ in upper if 0.0 < b < T_MAX)
    pts = sorted(cuts)
    WL = WU = 0.0
    segments, bad = [], False
    for s, t in zip(pts[:-1], pts[1:]):
        mid = 0.5 * (s + t)
        L, U = envelopes(lower, upper, mid)
        if L > U + 1e-12:
            bad = True
        WL += L * (t * t - s * s) / 2.0
        WU += U * (t * t - s * s) / 2.0
        segments.append({"s": s, "t": t, "L": L, "U": U})
    return WL, WU, segments, bad


def tail_interval(scales: list[ScaleObservation], h_grid: list[float], alpha: float,
                  cp_override: list[tuple[float, float]] | None = None) -> TailInterval:
    if not scales:
        raise ValueError("no scales")
    if any(s.M < 1 for s in scales):
        raise ValueError("every scale needs M_j >= 1 (otherwise the design is infeasible)")
    lower, upper, per_scale = _constraints(scales, h_grid, alpha, cp_override)
    WL, WU, segments, bad = integrate(lower, upper)
    diag = {"per_scale": per_scale, "raw_WL": WL, "raw_WU": WU, "segments": segments}
    if bad or WL > WU + 1e-12:
        diag["reason"] = "lower envelope exceeds upper envelope"
        return TailInterval(0.0, 1.0, True, diag)
    lo, hi = max(0.0, WL), min(1.0, WU)
    if lo > hi:
        diag["reason"] = "empty intersection with [0, 1]"
        return TailInterval(0.0, 1.0, True, diag)
    return TailInterval(lo, hi, False, diag)


def best_case_resolution(thresholds, depths, h_grid, alpha, pairs_per_scale=None) -> dict:
    """Deterministic (no data) limits of the tail interval for a given design:
    - min_possible_high: W_U when every scale observes K_j = 0 (CP upper bound only from M_j;
      with pairs_per_scale=None, M_j -> infinity so u_j = 0).
    - max_possible_low: W_L when every scale observes K_j = M_j.
    If min_possible_high > eps^2/4 the label certified_small is unreachable; if
    max_possible_low < eps^2 the label certified_substantial is unreachable."""
    J = len(depths)
    scales = [ScaleObservation(a, n, 0, 1) for a, n in zip(thresholds, depths)]
    if pairs_per_scale is None:
        zero = [(0.0, 0.0)] * J
        one = [(1.0, 1.0)] * J
    else:
        zero, one = [], []
        for M in pairs_per_scale:
            zero.append(clopper_pearson(0, M, alpha / J))
            one.append(clopper_pearson(M, M, alpha / J))
    hi = tail_interval(scales, h_grid, alpha, cp_override=zero)
    lo = tail_interval(scales, h_grid, alpha, cp_override=one)
    return {"min_possible_high": hi.high, "max_possible_low": lo.low,
            "inconsistent_flags": [hi.inconsistent, lo.inconsistent]}
