import itertools
import math

import numpy as np
import pytest

from rlvr_audit.decomposition import _components, decompose_w
from rlvr_audit.estimators import per_question


def _pmf(n, p):
    return [math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]


def test_noise_free_identity():
    """With p, q in {0, 1} there is no rollout noise; the parts follow the textbook formulas."""
    n = np.full(8, 4)
    kB = np.zeros(8)
    kR = np.array([4, 4, 4, 0, 4, 0, 0, 0])
    groups = np.array([3, 3, 3, 3, 4, 4, 4, 4])
    _, _, d, v = per_question(kB, n, kR, n)
    c = _components(d, v, groups, [3, 4])
    # group 3: d = 1,1,1,0 ; group 4: d = 1,0,0,0
    assert c["mu"].tolist() == [0.75, 0.25]
    assert c["w_within"].tolist() == pytest.approx([0.25, 0.25])          # sample variances (ddof=1)
    plugin = 0.5 * 0.25 ** 2 * 2
    assert c["between_plugin"] == pytest.approx(plugin)
    assert c["between"] == pytest.approx(plugin - 2 * 0.5 * 0.5 * 0.25 / 4)


# group -> list of (probability, (p, q)) question types
TYPES = {3: [(0.5, (0.0, 0.8)), (0.5, (0.1, 0.4))],
         4: [(0.7, (0.0, 0.3)), (0.3, (0.2, 0.9))]}


def _true_between_with_shares(shares):
    mus = {g: sum(w * (q - p) for w, (p, q) in TYPES[g]) for g in TYPES}
    mu = sum(shares[g] * mus[g] for g in TYPES)
    return sum(shares[g] * (mus[g] - mu) ** 2 for g in TYPES)


def _true_within(g):
    mu = sum(w * (q - p) for w, (p, q) in TYPES[g])
    return sum(w * ((q - p) - mu) ** 2 for w, (p, q) in TYPES[g])


def test_corrected_between_and_within_unbiased_by_enumeration():
    """Exact expectation over question types and binomial outcomes, group sizes fixed at 2 + 2,
    depth 2 per model: E[between] and E[W_g] equal their population values."""
    n, sizes = 2, {3: 2, 4: 2}
    slots = [g for g in (3, 4) for _ in range(sizes[g])]
    groups = np.array(slots)
    e_between, e_within = 0.0, {3: 0.0, 4: 0.0}
    per_slot = []
    for g in slots:
        opts = []
        for wt, (p, q) in TYPES[g]:
            for kb, kr in itertools.product(range(n + 1), repeat=2):
                opts.append((wt * _pmf(n, p)[kb] * _pmf(n, q)[kr], kb, kr))
        per_slot.append(opts)
    for combo in itertools.product(*per_slot):
        pr = math.prod(c[0] for c in combo)
        if pr == 0:
            continue
        kB = np.array([c[1] for c in combo], float)
        kR = np.array([c[2] for c in combo], float)
        nn = np.full(len(combo), n, float)
        _, _, d, v = per_question(kB, nn, kR, nn)
        c = _components(d, v, groups, [3, 4])
        e_between += pr * c["between"]
        e_within[3] += pr * c["w_within"][0]
        e_within[4] += pr * c["w_within"][1]
    assert e_between == pytest.approx(_true_between_with_shares({3: 0.5, 4: 0.5}), abs=1e-12)
    assert e_within[3] == pytest.approx(_true_within(3), abs=1e-12)
    assert e_within[4] == pytest.approx(_true_within(4), abs=1e-12)


def test_decompose_w_report_fields_and_intervals():
    rng = np.random.default_rng(1)
    m = 120
    groups = np.where(np.arange(m) < 60, 3, 4)
    q = np.where(groups == 3, rng.uniform(0.3, 0.9, m), rng.uniform(0.0, 0.5, m))
    n = np.full(m, 16)
    kR = rng.binomial(16, q)
    kB = rng.binomial(16, 0.02, m)
    res = decompose_w(kB, n, kR, n, groups, replicates=300, rng=np.random.default_rng(2))
    assert res["valid"] and [g["group"] for g in res["groups"]] == [3, 4]
    assert res["between_ci"][0] <= res["between"] <= res["between_ci"][1]
    assert abs(res["sum_of_parts"] - res["w_total"]) < 0.01      # parts add up to about the total
    assert 0 < res["share_between"] < 1


def test_too_small_groups_are_reported_not_crashing():
    res = decompose_w([0, 1, 2], [4, 4, 4], [1, 2, 3], [4, 4, 4], [3, 3, 4], replicates=10)
    assert res["valid"] is False
