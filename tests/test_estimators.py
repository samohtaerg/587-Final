"""Hand-computed tables and exact-enumeration identities (no simulation)."""
import itertools
import math
from fractions import Fraction

import numpy as np
import pytest

from rlvr_audit.estimators import (decision_label, hoeffding_pair_interval, pair_products, w_count,
                                   w_fixed_panel)


def test_hand_computed_table():
    # three questions, depth 4 for both models
    kB, kR, n = [1, 2, 0], [3, 2, 4], [4, 4, 4]
    # d = [0.5, 0.0, 1.0]; mean 0.5; sample var = ((0)^2+(0.5)^2+(0.5)^2)/2 = 0.25
    # v = q(1-q)/3 + p(1-p)/3 : q=[.75,.5,1], p=[.25,.5,0] -> [.0625+.0625, .0833+.0833, 0] = [.125, .1667, 0]
    r = w_count(kB, n, kR, n)
    assert r["mean_gain"] == pytest.approx(0.5)
    assert r["naive_variance"] == pytest.approx(0.25)
    assert r["noise_correction"] == pytest.approx((0.125 + 1 / 6) / 3)
    assert r["w_count_unclipped"] == pytest.approx(0.25 - (0.125 + 1 / 6) / 3)


def test_negative_estimate_is_not_clipped():
    r = w_count([2, 2], [4, 4], [2, 2], [4, 4])
    assert r["w_count_unclipped"] < 0
    assert r["w_count_sqrt_display"] == 0.0


def test_m_less_than_two_returns_no_estimate():
    r = w_count([1], [4], [2], [4])
    assert r["valid"] is False and math.isnan(r["w_count_unclipped"])


def test_requires_two_rollouts():
    with pytest.raises(ValueError):
        w_count([1, 1], [1, 4], [1, 1], [4, 4])


def _binom_pmf(n, p):
    return [Fraction(math.comb(n, k)) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]


# A three-type question distribution with exact rational success probabilities.
TYPES = [(Fraction(1, 2), (Fraction(1, 5), Fraction(3, 5))),   # (prob, (p, q))
         (Fraction(1, 3), (Fraction(1, 2), Fraction(1, 2))),
         (Fraction(1, 6), (Fraction(0), Fraction(9, 10)))]


def _true_W():
    mu = sum(w * (q - p) for w, (p, q) in TYPES)
    return sum(w * ((q - p) - mu) ** 2 for w, (p, q) in TYPES)


@pytest.mark.parametrize("depths", [[(2, 2), (2, 2)], [(2, 3), (4, 2)], [(3, 3), (2, 2), (2, 4)]])
def test_count_estimator_exactly_unbiased_by_enumeration(depths):
    """E[W_count] = W summed exactly over question types and binomial outcomes,
    including different pre-specified depths per question."""
    m = len(depths)
    expect = Fraction(0)
    for combo in itertools.product(range(len(TYPES)), repeat=m):
        w_types = math.prod(TYPES[t][0] for t in combo)
        pmfs = [(_binom_pmf(nB, TYPES[t][1][0]), _binom_pmf(nR, TYPES[t][1][1])) for t, (nB, nR) in zip(combo, depths)]
        for outcome in itertools.product(*[itertools.product(range(nB + 1), range(nR + 1)) for nB, nR in depths]):
            pr = w_types
            d, v = [], []
            for (kB, kR), (nB, nR), (pmB, pmR) in zip(outcome, depths, pmfs):
                pr *= pmB[kB] * pmR[kR]
                ph, qh = Fraction(kB, nB), Fraction(kR, nR)
                d.append(qh - ph)
                v.append(qh * (1 - qh) / (nR - 1) + ph * (1 - ph) / (nB - 1))
            dbar = sum(d) / m
            est = sum((x - dbar) ** 2 for x in d) / (m - 1) - sum(v) / m
            expect += pr * est
    assert expect == _true_W()


def test_paired_product_exactly_unbiased_by_enumeration():
    """E[U] = E[A B]/2 = W for r = 1 and r = 2 rollouts per half."""
    for r in (1, 2):
        expect = Fraction(0)
        for ta, tb in itertools.product(range(len(TYPES)), repeat=2):
            wt = TYPES[ta][0] * TYPES[tb][0]
            (pa, qa), (pb, qb) = TYPES[ta][1], TYPES[tb][1]
            # each half: four independent binomials; halves independent
            def half_mean(p_a, q_a, p_b, q_b):
                e = Fraction(0)
                for kBa, kRa, kBb, kRb in itertools.product(range(r + 1), repeat=4):
                    pr = (_binom_pmf(r, p_a)[kBa] * _binom_pmf(r, q_a)[kRa] *
                          _binom_pmf(r, p_b)[kBb] * _binom_pmf(r, q_b)[kRb])
                    e += pr * (Fraction(kRa - kBa, r) - Fraction(kRb - kBb, r))
                return e
            EA = half_mean(pa, qa, pb, qb)
            expect += wt * EA * EA / 2  # halves independent given the questions
        assert expect == _true_W()


def test_pair_products_formula():
    U = pair_products([0.5], [0.0], [0.25], [-0.25])
    assert U[0] == pytest.approx(0.5 * 0.5 / 2)


def test_fixed_panel_correction_factor_differs_from_population():
    kB, kR, n = [1, 2, 0, 3], [3, 2, 4, 1], [4, 4, 4, 4]
    pop = w_count(kB, n, kR, n)
    fp = w_fixed_panel(kB, n, kR, n)
    m = 4
    assert fp["fixed_panel_noise_correction"] == pytest.approx((1 - 1 / m) * pop["noise_correction"])
    assert fp["fixed_panel_naive_variance"] == pytest.approx(pop["naive_variance"] * (m - 1) / m)
    assert fp["fixed_panel_w_unclipped"] != pytest.approx(pop["w_count_unclipped"])


def test_hoeffding_interval_and_labels():
    iv = hoeffding_pair_interval(np.zeros(100), 0.05)
    half = 4 * math.sqrt(math.log(40) / 200)
    assert iv.low == 0.0 and iv.high == pytest.approx(half)
    empty = hoeffding_pair_interval(np.full(10_000, -2.0), 0.05)
    assert empty.inconsistent and (empty.low, empty.high) == (0.0, 1.0)
    assert decision_label(0.0, 0.002, 0.1, "finite_sample_conservative") == "certified_small"
    assert decision_label(0.011, 0.5, 0.1, "finite_sample_conservative") == "certified_substantial"
    assert decision_label(0.003, 0.5, 0.1, "finite_sample_conservative") == "unresolved"
    assert decision_label(0.0, 0.002, 0.1, "approximate") == "approximate_small"
    assert decision_label(0.0, 0.002, 0.1, "finite_sample_conservative", partial=True) == "not_certified_partial_run"
