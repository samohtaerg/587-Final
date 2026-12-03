import math

import numpy as np
import pytest
from scipy.stats import beta as beta_dist

from rlvr_audit.tail_bounds import (ScaleObservation, beta_bound, best_case_resolution, clopper_pearson,
                                    integrate, tail_interval)


def test_clopper_pearson_boundaries():
    lo, hi = clopper_pearson(0, 10, 0.05)
    assert lo == 0.0 and hi == pytest.approx(1 - 0.025 ** (1 / 10))
    lo, hi = clopper_pearson(10, 10, 0.05)
    assert hi == 1.0 and lo == pytest.approx(0.025 ** (1 / 10))
    lo, hi = clopper_pearson(3, 10, 0.05)
    assert lo == pytest.approx(beta_dist.ppf(0.025, 3, 8)) and hi == pytest.approx(beta_dist.ppf(0.975, 4, 7))
    with pytest.raises(ValueError):
        clopper_pearson(0, 0, 0.05)


def test_beta_bound_range_and_formula():
    assert beta_bound(4, 0.01) == 1.0
    assert beta_bound(32, 1.0) == pytest.approx(2 * math.exp(-16))
    for n in (4, 8, 32):
        for h in (0.01, 0.32, 2.0):
            assert 0.0 <= beta_bound(n, h) <= 1.0
    with pytest.raises(ValueError):
        beta_bound(4, 0.0)


def test_half_factor_in_piecewise_integration():
    # A(t) = 1 on [0, 2]  =>  W = 1/2 * int_0^2 2t dt = 2, so the upper envelope gives 2 before clipping
    WL, WU, _, bad = integrate(lower=[], upper=[])
    assert WL == 0.0 and WU == pytest.approx(2.0) and not bad
    # constant c on [s, t] contributes c (t^2 - s^2) / 2
    WL, WU, _, _ = integrate(lower=[(0.5, 0.4)], upper=[(0.5, 0.4)])
    assert WL == pytest.approx(0.4 * 0.25 / 2)
    assert WU == pytest.approx(1.0 * 0.25 / 2 + 0.4 * (4 - 0.25) / 2)


def test_breakpoints_outside_support_are_not_moved_inside():
    # lower constraint at a - h < 0 says nothing about [0, 2]
    WL, _, segs, _ = integrate(lower=[(-0.1, 0.9)], upper=[])
    assert WL == 0.0
    # upper constraint at a + h > 2 never binds inside [0, 2]
    _, WU, _, _ = integrate(lower=[], upper=[(2.5, 0.0)])
    assert WU == pytest.approx(2.0)


def test_envelopes_monotone_and_interval_inside_unit():
    scales = [ScaleObservation(0.10, 32, 5, 20), ScaleObservation(0.20, 8, 10, 20), ScaleObservation(0.40, 4, 12, 20)]
    grid = [0.01, 0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.28, 2.0]
    ti = tail_interval(scales, grid, 0.05)
    assert 0.0 <= ti.low <= ti.high <= 1.0
    assert ti.point_estimate is None
    segs = ti.diagnostics["segments"]
    Ls = [s["L"] for s in segs]
    Us = [s["U"] for s in segs]
    assert all(a >= b - 1e-12 for a, b in zip(Ls, Ls[1:]))
    assert all(a >= b - 1e-12 for a, b in zip(Us, Us[1:]))
    assert all(l <= u + 1e-12 for l, u in zip(Ls, Us))


def test_inconsistent_envelopes_return_unit_interval_with_flag():
    # force contradictory CP intervals: scale 0 says the tail beyond 0.4 is ~1, scale 1 says beyond 0.1 is ~0
    scales = [ScaleObservation(1.5, 10**6, 0, 1), ScaleObservation(0.1, 10**6, 0, 1)]
    ti = tail_interval(scales, [0.01], 0.05, cp_override=[(1.0, 1.0), (0.0, 0.0)])
    assert ti.inconsistent and (ti.low, ti.high) == (0.0, 1.0)


def test_true_tail_lies_inside_envelope_when_cp_covers():
    # deterministic check of the inequalities: for a known T distribution, plug in the exact
    # z_j as a degenerate "CP interval"; the true W must lie in [W_L, W_U].
    T_vals = np.array([-0.6, -0.1, 0.0, 0.3, 0.9])
    probs = np.array([0.1, 0.2, 0.3, 0.25, 0.15])
    W_true = 0.5 * float(np.sum(probs * T_vals ** 2))
    thresholds, depths = [0.10, 0.20, 0.40], [32, 8, 4]
    grid = [0.01, 0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.28, 2.0]
    # an envelope built from A(a) itself (beta-free limit) brackets W; with beta added it stays valid
    cp = []
    for a in thresholds:
        z = float(np.sum(probs[np.abs(T_vals) > a]))
        cp.append((z, z))
    scales = [ScaleObservation(a, 10 ** 6, 0, 1) for a in thresholds]
    ti = tail_interval(scales, grid, 0.05, cp_override=cp)
    assert ti.low - 1e-9 <= W_true <= ti.high + 1e-9


def test_best_case_resolution_default_design_cannot_certify_small():
    res = best_case_resolution([0.10, 0.20, 0.40], [32, 8, 4],
                               [0.01, 0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.28, 2.0], 0.05)
    assert res["min_possible_high"] > 0.1 ** 2 / 4
