"""Budget allocation for the compared sampling designs (decided before any outcome is read).

Cost unit: one generation of one model on one question. A pair of questions at depth n
(per question, per model) costs 2 questions x 2 models x n = 4n generations.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


def pair_cost(depth: int) -> int:
    return 4 * int(depth)


@dataclass
class ScaleAllocation:
    scale: int
    depth: int
    threshold: float | None
    n_pairs: int

    @property
    def n_questions(self) -> int:
        return 2 * self.n_pairs

    @property
    def cost(self) -> int:
        return pair_cost(self.depth) * self.n_pairs


@dataclass
class Allocation:
    design: str
    budget_requested: int
    feasible: bool
    infeasible_reason: str | None
    scales: list[ScaleAllocation] = field(default_factory=list)

    @property
    def n_pairs(self) -> int:
        return sum(s.n_pairs for s in self.scales)

    @property
    def n_questions(self) -> int:
        return sum(s.n_questions for s in self.scales)

    @property
    def budget_used(self) -> int:
        return sum(s.cost for s in self.scales) if self.feasible else 0

    @property
    def unused_budget(self) -> int:
        return self.budget_requested - self.budget_used

    @property
    def depths(self) -> list[int]:
        return [s.depth for s in self.scales]

    def summary(self) -> dict:
        d = asdict(self)
        d.update({"n_pairs": self.n_pairs, "n_questions": self.n_questions, "budget_used": self.budget_used,
                  "unused_budget": self.unused_budget,
                  "allocation_by_scale": [{"scale": s.scale, "depth": s.depth, "threshold": s.threshold,
                                           "n_pairs": s.n_pairs, "cost": s.cost} for s in self.scales]})
        d.pop("scales")
        return d


def _depth_problem(depth: int, pool_depth: int) -> str | None:
    if depth < 2:
        return f"depth {depth} < 2"
    if depth % 2:
        return f"depth {depth} is odd (paired split needs two equal halves)"
    if depth > pool_depth:
        return f"depth {depth} exceeds the pool's {pool_depth} rollouts per model"
    return None


def uniform_allocation(budget: int, depth: int, pool_questions: int, pool_depth: int,
                       design: str | None = None) -> Allocation:
    name = design or f"uniform_n{depth}"
    problem = _depth_problem(depth, pool_depth)
    M = budget // pair_cost(depth)
    if problem is None and M == 0:
        problem = f"budget {budget} < cost of one pair ({pair_cost(depth)})"
    if problem is None and 2 * M > pool_questions:
        problem = f"needs {2 * M} questions but the pool has {pool_questions}"
    if problem:
        return Allocation(name, budget, False, problem, [])
    return Allocation(name, budget, True, None, [ScaleAllocation(0, depth, None, M)])


def multidepth_allocation(budget: int, depths: list[int], thresholds: list[float] | None,
                          pool_questions: int, pool_depth: int, design: str = "multidepth") -> Allocation:
    """Equal generation budget per scale: M_j = floor(B / (J * 4 n_j)). Leftover budget is not
    re-spent. If any M_j == 0 the whole design is infeasible (no scale is silently dropped)."""
    J = len(depths)
    thresholds = list(thresholds) if thresholds is not None else [None] * J
    if len(thresholds) != J:
        raise ValueError("thresholds and depths must have equal length")
    problems, scales = [], []
    for j, (n, a) in enumerate(zip(depths, thresholds)):
        p = _depth_problem(n, pool_depth)
        if p:
            problems.append(f"scale {j}: {p}")
        M = budget // (J * pair_cost(n))
        if M == 0:
            problems.append(f"scale {j} (n={n}) gets M_j = 0 at budget {budget}")
        scales.append(ScaleAllocation(j, n, a, M))
    need = sum(s.n_questions for s in scales)
    if not problems and need > pool_questions:
        problems.append(f"needs {need} questions but the pool has {pool_questions}")
    if problems:
        return Allocation(design, budget, False, "; ".join(problems), [])
    return Allocation(design, budget, True, None, scales)


def design_allocations(cfg: dict, pool_questions: int, pool_depth: int, budget: int,
                       control: bool = False) -> list[Allocation]:
    if control:
        out = [uniform_allocation(budget, n, pool_questions, pool_depth) for n in cfg["control"]["uniform_depths"]]
        out.append(multidepth_allocation(budget, cfg["control"]["multiscale_depths_per_model"],
                                         cfg["multiscale"]["thresholds"], pool_questions, pool_depth,
                                         design=control_multidepth_name(cfg)))
        return out
    out = [uniform_allocation(budget, n, pool_questions, pool_depth) for n in cfg["replay"]["uniform_depths"]]
    out.append(multidepth_allocation(budget, cfg["multiscale"]["depths_per_model"], cfg["multiscale"]["thresholds"],
                                     pool_questions, pool_depth, design="multidepth"))
    return out


def control_multidepth_name(cfg: dict) -> str:
    return "multidepth_control_" + "_".join(str(n) for n in cfg["control"]["multiscale_depths_per_model"])
