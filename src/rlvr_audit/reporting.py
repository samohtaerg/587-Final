"""Figures (four groups) and report.md. Numbers are filled in from artifacts; wording is
kept descriptive: the reference is an estimate, replays share one bank, intervals are
labelled approximate vs finite-sample-conservative."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .cache import combined_costs
from .common import Paths, read_json, utc_now
from .tail_bounds import best_case_resolution

# Bauhaus-derived palette. Uniform depths are ordered -> one blue ramp (light->dark);
# the multidepth design is red; black is reserved for the reference estimate.
BLUE_RAMP = {4: "#8FB0E0", 8: "#4F7CC4", 16: "#1E4FA3", 32: "#0B2A66"}
RED = "#C8102E"
YELLOW = "#E0A100"
BLACK = "#111111"
GRAY = "#8A8A8A"
GRID = "#E6E6E6"


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#555555", "axes.grid": True, "grid.color": GRID,
                         "grid.linewidth": 0.6, "legend.frameon": False, "figure.dpi": 150,
                         "savefig.bbox": "tight"})
    return plt


def _design_color(design: str) -> str:
    if design.startswith("uniform_n"):
        return BLUE_RAMP.get(int(design.split("uniform_n")[1]), "#1E4FA3")
    return RED


def _design_order(designs) -> list[str]:
    uni = sorted([d for d in designs if d.startswith("uniform_n")], key=lambda d: int(d.split("n")[-1]))
    return uni + sorted(d for d in designs if not d.startswith("uniform_n"))


def _watermark(fig, mock: bool, partial: bool):
    msgs = []
    if mock:
        msgs.append("MOCK BACKEND - NOT LLM RESULTS")
    if partial:
        msgs.append("PARTIAL RUN - DESCRIPTIVE ONLY")
    if msgs:
        fig.text(0.5, 0.5, "\n".join(msgs), ha="center", va="center", fontsize=20, color=RED, alpha=0.25,
                 rotation=20, transform=fig.transFigure)


def _save(fig, path: Path):
    fig.savefig(path.with_suffix(".png"))
    fig.savefig(path.with_suffix(".pdf"))


def _thresholds(ax, eps: float):
    """Two dashed gray decision thresholds, labelled inside the right edge."""
    x1 = ax.get_xlim()[1]
    for val, lab in ((eps ** 2 / 4, f"eps^2/4 = {eps**2/4:g}"), (eps ** 2, f"eps^2 = {eps**2:g}")):
        ax.axhline(val, color=GRAY, lw=0.8, ls=(0, (4, 3)), zorder=1)
        ax.text(x1, val, lab + " ", va="bottom", ha="right", fontsize=6.5, color="#555555", zorder=6,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 0.5})


def _short(design: str) -> str:
    if design.startswith("uniform_n"):
        return "uniform n=" + design.split("uniform_n")[1]
    if design.startswith("multidepth_control_"):
        return "multi " + "/".join(design.split("_")[2:]) + " (control)"
    if design == "multidepth":
        return "multidepth"
    return design


def _design_legend(fig, designs, extra=None, ncol=None):
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=_design_color(d), marker="o", lw=2, ms=4, label=_short(d)) for d in designs]
    handles += list(extra or [])
    fig.legend(handles=handles, loc="lower center", ncol=ncol or len(handles), fontsize=7.5,
               bbox_to_anchor=(0.5, -0.02))


def _dodge(x: np.ndarray, k: int, K: int, step: float = 0.045) -> np.ndarray:
    return x * 2 ** ((k - (K - 1) / 2) * step)


# ----------------------------------------------------------------------------- figure 1
def fig_gain_heterogeneity(ref: dict, eps: float, out: Path, mock: bool, partial: bool):
    plt = _plt()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.0, 3.4), gridspec_kw={"width_ratios": [1.15, 1]})
    d = np.array(ref["per_question"]["d"])
    D = ref["depth"]
    bins = np.arange(-1 - 1 / (2 * D), 1 + 1 / D, 2 / D) if D <= 32 else 41
    a1.hist(d, bins=bins, color="#1E4FA3", edgecolor="white", linewidth=0.6)
    a1.axvline(float(d.mean()), color=BLACK, lw=1.0)
    a1.text(float(d.mean()), a1.get_ylim()[1] * 0.95, f"  mean {d.mean():+.3f}", fontsize=7, va="top")
    a1.set_xlabel("observed per-question gain  d_i = q_hat_i - p_hat_i")
    a1.set_ylabel("questions")
    a1.set_title(f"Reference pool: observed d_i ({len(d)} questions, {D} rollouts/model)\n"
                 "includes finite-rollout noise; NOT the distribution of Delta(X)", fontsize=8)
    e = ref["estimates"]
    items = [("naive\nvariance", e["naive_variance"], None, GRAY),
             ("noise\ncorrection", e["noise_correction"], None, YELLOW),
             ("W_count\n(approx. CI)", e["w_count_unclipped"], ref.get("bootstrap_count"), BLACK)]
    pc = ref.get("paired_check")
    if pc:
        items.append(("W_pair check\n(approx. CI)", pc["w_pair_unclipped"], pc.get("bootstrap_pair"), RED))
    for i, (lab, val, ci, col) in enumerate(items):
        if ci:
            a2.errorbar([i], [val], yerr=[[val - ci["low"]], [ci["high"] - val]], fmt="o", ms=6, color=col,
                        ecolor=col, elinewidth=1.4, capsize=3)
        else:
            a2.bar([i], [val], width=0.5, color=col)
        a2.text(i, val, f"  {val:.4f}", fontsize=7, va="bottom", ha="left")
    a2.axhline(0, color="#555555", lw=0.6)
    a2.set_xticks(range(len(items)), [x[0] for x in items], fontsize=7.5)
    a2.set_xlim(-0.6, len(items) - 0.2)
    a2.set_ylabel("variance scale (success-probability^2)")
    a2.set_title("W = Var(Delta(X)) on the reference pool\nnaive = observed spread; W_count = naive - correction",
                 fontsize=8)
    _thresholds(a2, eps)
    _watermark(fig, mock, partial)
    _save(fig, out)
    plt.close(fig)


# ----------------------------------------------------------------------------- figure 5
GROUP_COLORS = {3: "#1E4FA3", 4: RED}


def fig_decomposition(dec: dict, ref: dict, eps: float, out: Path, mock: bool, partial: bool):
    plt = _plt()
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.5, 3.6), gridspec_kw={"width_ratios": [1, 1.35]})
    groups = dec["groups"]
    for i, g in enumerate(groups):
        c = GROUP_COLORS.get(g["group"], GRAY)
        lo, hi = g["mean_gain_ci"] or (g["mean_gain"], g["mean_gain"])
        a1.errorbar([i], [g["mean_gain"]], yerr=[[g["mean_gain"] - lo], [hi - g["mean_gain"]]], fmt="o", ms=7,
                    color=c, capsize=4, lw=1.6)
        a1.text(i + 0.08, g["mean_gain"], f"{g['mean_gain']:.3f}\nbase {g['base_accuracy']:.2f} -> "
                f"RLVR {g['rlvr_accuracy']:.2f}\n{g['m']} questions", fontsize=7, va="center")
    a1.set_xticks(range(len(groups)), [f"{g['group']} numbers" for g in groups])
    a1.set_xlim(-0.5, len(groups) - 0.1)
    a1.set_ylabel("mean gain (RLVR - base success rate)")
    a1.set_title("Average gain by number count (approx. 95% CI)", fontsize=8.5)
    items = [("total W", dec["w_total"], (ref.get("bootstrap_count") or {}), BLACK),
             ("between\ngroups", dec["between"], dec["between_ci"], YELLOW),
             ("within groups\n(weighted)", dec["within"], dec["within_ci"], GRAY)]
    for g in groups:
        items.append((f"within\n{g['group']} numbers", g["w_within"], g["w_within_ci"], GROUP_COLORS.get(g["group"], GRAY)))
    for i, (lab, val, ci, col) in enumerate(items):
        if isinstance(ci, dict):
            ci = [ci.get("low"), ci.get("high")] if ci.get("low") is not None else None
        if ci:
            a2.errorbar([i], [val], yerr=[[val - ci[0]], [ci[1] - val]], fmt="o", ms=6, color=col, capsize=3, lw=1.4)
        else:
            a2.plot([i], [val], "o", color=col, ms=6)
        a2.text(i + 0.1, val, f"{val:.4f}", fontsize=7, va="bottom")
    a2.axhline(0, color="#555555", lw=0.6)
    a2.set_xticks(range(len(items)), [x[0] for x in items], fontsize=7)
    a2.set_xlim(-0.5, len(items) - 0.2)
    a2.set_ylabel("variance scale")
    share = dec.get("share_between")
    sci = dec.get("share_between_ci")
    a2.set_title(f"W = between + within; between share {share:.0%}"
                 + (f" [{sci[0]:.0%}, {sci[1]:.0%}]" if sci else ""), fontsize=8.5)
    _thresholds(a2, eps)
    fig.suptitle(f"Where the heterogeneity comes from ({dec['pool']} pool, {dec['depth']} rollouts per model)",
                 fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    _watermark(fig, mock, partial)
    _save(fig, out)
    plt.close(fig)


# ----------------------------------------------------------------------------- figure 2
def _point_rows(rep: pd.DataFrame) -> pd.DataFrame:
    """One row per (bank, replay, design, budget). The control results hold two banks
    (control_base, control_rlvr) with the same replay ids, so the bank is part of the key."""
    f = rep[(rep["feasible"] == True) & (rep["interval_method"] == "bootstrap_count_approx")]  # noqa: E712
    key = ["bank_label", "replay_id", "design", "budget_requested"] if "bank_label" in f else \
        ["replay_id", "design", "budget_requested"]
    return f.drop_duplicates(key)


def fig_equal_budget(rep: pd.DataFrame, ref: dict, eps: float, out: Path, mock: bool, partial: bool):
    plt = _plt()
    pts = _point_rows(rep).copy()
    ref_w = ref["estimates"]["w_count_unclipped"]
    ref_ci = ref.get("bootstrap_count")
    pts["absdev"] = (pts["w_count_unclipped"] - ref_w).abs()
    designs = _design_order(pts["design"].unique())
    fig, axes = plt.subplots(1, 3, figsize=(13.0, 4.0))
    panels = ((axes[0], "w_count_unclipped", "W_count (full-count estimator)", True),
              (axes[1], "w_pair_unclipped", "W_pair (paired-split estimator)", True),
              (axes[2], "absdev", "|W_count - reference estimate|\n(distance to an estimate, not true error)", False))
    for ax, col, title, show_ref in panels:
        if show_ref:
            if ref_ci:
                ax.axhspan(ref_ci["low"], ref_ci["high"], color="#DDDDDD", alpha=0.7, lw=0, zorder=0)
            ax.axhline(ref_w, color=BLACK, lw=1.2, zorder=2)
        for k, design in enumerate(designs):
            g = pts[pts["design"] == design].groupby("budget_requested")
            x = _dodge(g["budget_used"].median().to_numpy(dtype=float), k, len(designs))
            med = g[col].median().to_numpy()
            lo, hi = g[col].quantile(0.1).to_numpy(), g[col].quantile(0.9).to_numpy()
            c = _design_color(design)
            ax.plot(x, med, "-", color=c, lw=1.2, alpha=0.8, zorder=3)
            ax.errorbar(x, med, yerr=[med - lo, hi - med], fmt="o", color=c, ms=4, elinewidth=1.6, capsize=0,
                        zorder=4)
        ax.set_xscale("log", base=2)
        ax.set_xlabel("generations actually used (budget_used)")
        ax.set_title(title, fontsize=8.5)
        if show_ref:
            ax.set_ylabel("estimate of W")
            _thresholds(ax, eps)
        else:
            ax.set_ylabel("median absolute distance")
            if ref_ci:
                half = (ref_ci["high"] - ref_ci["low"]) / 2
                ax.axhline(half, color=GRAY, lw=0.8, ls=(0, (4, 3)))
                ax.text(ax.get_xlim()[1], half, "half-width of reference CI ", fontsize=6.5, va="bottom",
                        ha="right", color="#555555")
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    extra = [Line2D([], [], color=BLACK, lw=1.2, label="reference estimate"),
             Patch(color="#DDDDDD", label="reference approx. CI")]
    _design_legend(fig, designs, extra)
    fig.suptitle("Equal-budget replays on ONE observed rollout bank: replay median, bars = 10-90% of replays "
                 "(conditional variability, not independent experiments)", fontsize=9)
    fig.tight_layout(rect=(0, 0.07, 1, 0.95))
    _watermark(fig, mock, partial)
    _save(fig, out)
    plt.close(fig)


# ----------------------------------------------------------------------------- figure 3
def fig_intervals(rep: pd.DataFrame, eps: float, out: Path, mock: bool, partial: bool):
    plt = _plt()
    from matplotlib.lines import Line2D
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11.0, 4.0))
    feas = rep[rep["feasible"] == True].copy()  # noqa: E712
    feas["width"] = feas["interval_high"] - feas["interval_low"]
    designs = _design_order(feas["design"].unique())
    specs = [(a1, ("tail_multiscale", "conservative_pair_interval"), "finite-sample-conservative intervals",
              ("tail (multidepth only)", "Hoeffding pair bound")),
             (a2, ("bootstrap_count_approx", "bootstrap_pair_approx"), "approximate bootstrap intervals",
              ("bootstrap W_count", "bootstrap W_pair"))]
    for ax, methods, title, names in specs:
        for k, design in enumerate(designs):
            for m, ls in zip(methods, ("-", (0, (3, 2)))):
                sub = feas[(feas["design"] == design) & (feas["interval_method"] == m)]
                if sub.empty:
                    continue
                g = sub.groupby("budget_requested")
                x = _dodge(g["budget_used"].median().to_numpy(dtype=float), k, len(designs), 0.03)
                ax.plot(x, g["width"].median().to_numpy(), ls=ls, marker="o", ms=3.5, lw=1.6,
                        color=_design_color(design))
        gap = eps ** 2 - eps ** 2 / 4
        ax.set_xscale("log", base=2)
        ax.set_xlabel("generations actually used (budget_used)")
        ax.set_ylabel("median interval width")
        ax.set_title(title, fontsize=8.5)
        if ax is a1:
            ax.set_ylim(0, 1.08)
            ax.axhline(gap, color=GRAY, lw=0.8, ls=(0, (4, 3)))
            ax.text(ax.get_xlim()[1], gap, f"width {gap:g} = gap between thresholds ", fontsize=6.5, va="bottom",
                    ha="right", color="#555555")
        else:
            ax.set_yscale("log")
            ax.axhline(gap, color=GRAY, lw=0.8, ls=(0, (4, 3)))
            ax.text(ax.get_xlim()[1], gap, f"gap between thresholds ({gap:g}) ", fontsize=6.5, va="bottom",
                    ha="right", color="#555555")
        ax.legend(handles=[Line2D([], [], color="#555555", ls="-", label=names[0]),
                           Line2D([], [], color="#555555", ls=(0, (3, 2)), label=names[1])],
                  loc="upper right" if ax is a2 else "lower left", fontsize=7)
    _design_legend(fig, designs)
    inf = rep[rep["feasible"] == False].drop_duplicates(["design", "budget_requested"])  # noqa: E712
    note = ("infeasible, not run: " + "; ".join(f"{_short(r.design)} @ B={r.budget_requested}" for r in inf.itertuples())
            if len(inf) else "")
    fig.suptitle("Interval widths. Width 1 = the whole admissible range [0, 1]. The simple Hoeffding bound is not "
                 "an optimal uniform baseline." + ("\n" + note if note else ""), fontsize=8.5)
    fig.tight_layout(rect=(0, 0.07, 1, 0.93))
    _watermark(fig, mock, partial)
    _save(fig, out)
    plt.close(fig)


# ----------------------------------------------------------------------------- figure 4
def fig_control(ctrl: pd.DataFrame, out: Path, mock: bool, partial: bool):
    plt = _plt()
    banks = sorted(ctrl["bank_label"].dropna().unique())
    fig, axes = plt.subplots(1, len(banks), figsize=(5.2 * len(banks), 3.6), squeeze=False)
    for ax, bank in zip(axes[0], banks):
        sub = ctrl[ctrl["bank_label"] == bank]
        pts = _point_rows(sub[sub["design"] != "full_control_bank"])
        top = pts.groupby("design")["budget_requested"].max()
        designs = _design_order(top.index)
        for i, design in enumerate(designs):
            s = pts[(pts["design"] == design) & (pts["budget_requested"] == top[design])]
            for off, col, c in ((-0.15, "naive_variance", RED), (0.15, "w_count_unclipped", "#1E4FA3")):
                med, lo, hi = s[col].median(), s[col].quantile(0.1), s[col].quantile(0.9)
                ax.errorbar([i + off], [med], yerr=[[med - lo], [hi - med]], fmt="o", color=c, ms=4, capsize=2, lw=1.2)
        full = sub[sub["design"] == "full_control_bank"]
        if len(full):
            f = full.iloc[0]
            ax.plot([len(designs)], [f["naive_variance"]], "o", color=RED, ms=5)
            ax.plot([len(designs)], [f["w_count_unclipped"]], "s", color=BLACK, ms=5)
        ax.axhline(0, color=BLACK, lw=0.8)
        ax.set_xticks(range(len(designs) + 1),
                      [f"{_short(d).replace(' (control)', '')}\nB={int(top[d])}" for d in designs] + ["full bank\n16 vs 16"],
                      fontsize=7)
        ax.set_ylabel("variance scale")
        ax.set_title(f"{bank.replace('control_', '')} checkpoint vs itself: true W = 0", fontsize=8.5)
    from matplotlib.lines import Line2D
    fig.legend(handles=[Line2D([], [], color=RED, marker="o", ls="", label="naive variance (no noise correction)"),
                        Line2D([], [], color="#1E4FA3", marker="o", ls="", label="noise-corrected W_count"),
                        Line2D([], [], color=BLACK, marker="s", ls="", label="W_count, all questions")],
               loc="lower center", ncol=3, fontsize=7.5, bbox_to_anchor=(0.5, -0.02))
    fig.suptitle("Same-checkpoint control: two disjoint rollout streams of one model as the two arms "
                 "(replay median, bars = 10-90%, largest feasible budget per design)", fontsize=8.5)
    fig.tight_layout(rect=(0, 0.07, 1, 0.93))
    _watermark(fig, mock, partial)
    _save(fig, out)
    plt.close(fig)


# ----------------------------------------------------------------------------- report
def _fmt(x, nd=4):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return f"{x:.{nd}f}"


def _uses_mock(paths: Paths) -> bool:
    for f in Path(paths.generations).glob("*/*.jsonl"):
        with open(f, encoding="utf-8") as fh:
            line = fh.readline()
            if line and json.loads(line).get("backend") == "mock":
                return True
    return False


def make_report(cfg: dict, paths: Paths, manifest: dict, log=print) -> None:
    eps = float(cfg["experiment"]["epsilon_primary"])
    alpha = float(cfg["experiment"]["alpha"])
    refsum = read_json(paths.reference_summary)
    ledger = combined_costs(paths.costs, caps={k: cfg["experiment"][k] for k in
                                               ("max_physical_generations", "max_physical_output_tokens")})
    rep = pd.read_parquet(paths.replay_results) if paths.replay_results.exists() else None
    ctrl = pd.read_parquet(paths.control_results) if paths.control_results.exists() else None
    mock = _uses_mock(paths)
    partial = bool(refsum and refsum["reference"]["analysis_mode"] != "full") or \
        bool(rep is not None and (rep["analysis_mode"] != "full").any())
    paths.figures.mkdir(parents=True, exist_ok=True)
    figs = []
    if refsum:
        fig_gain_heterogeneity(refsum["reference"], eps, paths.figures / "fig1_gain_heterogeneity", mock, partial)
        figs.append("fig1_gain_heterogeneity")
        dec_ref = (refsum.get("decomposition_by_n_numbers") or {}).get("reference") or {}
        if dec_ref.get("valid"):
            fig_decomposition(dec_ref, refsum["reference"], eps, paths.figures / "fig5_where_heterogeneity_comes_from",
                              mock, partial)
            figs.append("fig5_where_heterogeneity_comes_from")
    if rep is not None and refsum:
        fig_equal_budget(rep, refsum["reference"], eps, paths.figures / "fig2_equal_budget", mock, partial)
        fig_intervals(rep, eps, paths.figures / "fig3_intervals", mock, partial)
        figs += ["fig2_equal_budget", "fig3_intervals"]
    if ctrl is not None:
        fig_control(ctrl, paths.figures / "fig4_same_checkpoint_control", mock, partial)
        figs.append("fig4_same_checkpoint_control")

    L = []
    title = "# RLVR within-task heterogeneity audit: report"
    if mock:
        title += "\n\n> **MOCK BACKEND. These numbers come from a test stub, not from any LLM. Do not cite.**"
    L += [title, "", f"Generated {utc_now()} from frozen config hash `{manifest['freeze_hash'][:16]}...`.", ""]
    stops = ledger.get("stops", [])
    L += ["## 0. Status", ""]
    L.append(f"- Analysis mode: **{'partial (descriptive only, no certified labels)' if partial else 'full pools'}**.")
    if stops:
        L.append(f"- Collection stopped by the physical budget cap: {stops[-1]}")
    if refsum:
        L.append(f"- Reference completeness: {refsum['reference']['completeness']}")
    L += ["", "## 1. Setup", ""]
    for role, spec in manifest["models"].items():
        L.append(f"- {role}: `{spec['model_id']}` @ `{spec['revision']}` (tokenizer `{spec['tokenizer_revision']}`)")
    L += [f"- Task: reasoning-gym countdown {cfg['task']}", f"- Prompt format: `{cfg['prompt']['format']}`; "
          f"decode: {manifest['decode_config']}", f"- Verifier: `{manifest['verifier_version']}`; stop token ids "
          f"{manifest.get('stop_token_ids')}",
          f"- Pools: audit {cfg['pools']['audit']}, reference {cfg['pools']['reference']}", ""]

    L += ["## 2. Costs", "", "| run | physical calls | successful | failed attempts | output tokens | wall time (h) |",
          "|---|---:|---:|---:|---:|---:|"]
    for k, v in (ledger.get("by_run") or {}).items():
        L.append(f"| {k} | {v['physical_calls']} | {v['successful_generations']} | {v['failed_attempts']} | "
                 f"{v['output_tokens']:,} | {v['wall_time_s'] / 3600:.2f} |")
    t = ledger.get("totals")
    if t:
        L.append(f"| **total** | {t['physical_calls']} | {t['successful_generations']} | {t['failed_attempts']} | "
                 f"{t['output_tokens']:,} | {t['wall_time_s'] / 3600:.2f} |")
    if rep is not None:
        pts = _point_rows(rep)
        L += ["", "Logical cost of one replay (what a single deployment of that design would consume):", "",
              "| design | budget | generations used | unused | output tokens (median) |", "|---|---:|---:|---:|---:|"]
        for d in _design_order(pts["design"].unique()):
            for b, g in pts[pts["design"] == d].groupby("budget_requested"):
                L.append(f"| {d} | {b} | {int(g['budget_used'].median())} | {int(g['unused_budget'].median())} | "
                         f"{int(g['consumed_output_tokens'].median()):,} |")
        L.append("\nThe bank's collection cost and a hypothetical single-design deployment cost are different things.")

    if refsum:
        r = refsum["reference"]
        e = r["estimates"]
        bc = r.get("bootstrap_count") or {}
        pc = r.get("paired_check") or {}
        L += ["", "## 3. Mean gain and heterogeneity on this task (reference pool)", "",
              f"- mean gain mu_hat = {_fmt(e['mean_gain'])}",
              f"- W_count = {_fmt(e['w_count_unclipped'], 5)} (sqrt for display: {_fmt(e['w_count_sqrt_display'], 3)}"
              " in success-probability units); question-level bootstrap interval "
              f"[{_fmt(bc.get('low'), 5)}, {_fmt(bc.get('high'), 5)}] (approximate) -> label `{bc.get('label')}`; "
              f"sensitivity labels {bc.get('labels_sensitivity')}",
              f"- paired check W_pair = {_fmt(pc.get('w_pair_unclipped'), 5)}; approximate interval "
              f"[{_fmt((pc.get('bootstrap_pair') or {}).get('low'), 5)}, {_fmt((pc.get('bootstrap_pair') or {}).get('high'), 5)}]; "
              f"finite-sample conservative (Hoeffding) interval [{_fmt((pc.get('conservative_pair_interval') or {}).get('low'), 4)}, "
              f"{_fmt((pc.get('conservative_pair_interval') or {}).get('high'), 4)}] -> "
              f"`{(pc.get('conservative_pair_interval') or {}).get('label')}`",
              f"- fixed-panel variant (variance over these {r['n_questions']} drawn questions only, a different target): "
              f"{_fmt(e.get('fixed_panel_w_unclipped'), 5)}", ""]
        crosses = bc.get("low") is not None and any(bc["low"] < thr < bc["high"] for thr in (eps ** 2 / 4, eps ** 2))
        if crosses:
            L.append("The approximate reference interval crosses a decision threshold, so no H0/H1 label is "
                     "assigned to this task, and no accuracy/power curve is computed against a binarized reference.")
        L += ["", "## 4. How much does ignoring rollout noise overstate heterogeneity?", "",
              f"- naive variance of d_i = {_fmt(e['naive_variance'], 5)}; noise correction = "
              f"{_fmt(e['noise_correction'], 5)} (at {r['depth']} rollouts per model)."]
        if e["w_count_unclipped"] > 0:
            L.append(f"- ratio naive / W_count = {e['naive_variance'] / e['w_count_unclipped']:.2f}.")
        aud = refsum.get("audit_full_bank_descriptive") or {}
        if aud.get("estimates"):
            ae = aud["estimates"]
            L.append(f"- audit bank, all {aud['n_questions']} questions x {aud['depth']} (descriptive): naive "
                     f"{_fmt(ae['naive_variance'], 5)}, correction {_fmt(ae['noise_correction'], 5)}, W_count "
                     f"{_fmt(ae['w_count_unclipped'], 5)}. Shallower depth means a larger correction.")

    decs = (refsum or {}).get("decomposition_by_n_numbers") or {}
    if decs:
        L += ["", "## 4b. Where does the heterogeneity come from? (3 vs 4 numbers)", "",
              "Law of total variance: W = between + within, with between = sum_g pi_g (mu_g - mu)^2 (corrected for "
              "the sampling error of the group means) and within = sum_g pi_g W_g (each W_g noise-corrected). "
              "Intervals are question-level bootstrap percentiles (approximate).", "",
              "| pool | group | questions | base acc. | RLVR acc. | mean gain [CI] | within-group W [CI] |",
              "|---|---|---:|---:|---:|---|---|"]

        def fmt_ci(ci, nd=4):
            return f"[{ci[0]:.{nd}f}, {ci[1]:.{nd}f}]" if ci else "n/a"

        for name, dec in decs.items():
            if not dec.get("valid"):
                L.append(f"| {name} | (not enough questions per group: {dec.get('reason')}) | | | | | |")
                continue
            for g in dec["groups"]:
                L.append(f"| {name} ({dec['depth']} rollouts) | {g['group']} numbers | {g['m']} | {g['base_accuracy']:.3f} | "
                         f"{g['rlvr_accuracy']:.3f} | {g['mean_gain']:.3f} {fmt_ci(g['mean_gain_ci'], 3)} | "
                         f"{g['w_within']:.4f} {fmt_ci(g['w_within_ci'])} |")
        L += ["", "| pool | total W | between groups [CI] | within groups [CI] | between + within | between share [CI] |",
              "|---|---:|---|---|---:|---|"]
        for name, dec in decs.items():
            if dec.get("valid"):
                sci = dec["share_between_ci"]
                L.append(f"| {name} | {dec['w_total']:.4f} | {dec['between']:.4f} {fmt_ci(dec['between_ci'])} | "
                         f"{dec['within']:.4f} {fmt_ci(dec['within_ci'])} | {dec['sum_of_parts']:.4f} | "
                         f"{dec['share_between']:.0%} " + (f"[{sci[0]:.0%}, {sci[1]:.0%}]" if sci else "") + " |")
        L.append("\nThe number count is fixed by the generator before any model sees a question, so the between "
                 "part is heterogeneity explained by a property of the question itself; the within part is what "
                 "remains among questions of the same size.")

    fm = read_json(paths.failure_modes)
    if fm and fm.get("pools"):
        from .failure_modes import render_markdown
        L += [""] + render_markdown(fm["pools"])
        L.append(f"Details: `{paths.failure_modes_md.name}`; example outputs: `{paths.failure_examples_md.name}`.")

    if rep is not None and refsum:
        ref_w = refsum["reference"]["estimates"]["w_count_unclipped"]
        bc = refsum["reference"].get("bootstrap_count") or {}
        ref_half = (bc["high"] - bc["low"]) / 2 if bc.get("high") is not None else None
        pts = _point_rows(rep).copy()
        pts["absdev"] = (pts["w_count_unclipped"] - ref_w).abs()
        L += ["", "## 5. Questions vs. depth at equal budget (conditional replay variability)", "",
              f"{int(rep['replay_id'].nunique())} replays reuse ONE audit bank; the spreads below describe variability "
              "conditional on that bank, not independent experiments. Deviations are measured from the reference "
              "ESTIMATE, not from the true W.", "",
              "| budget | design | questions | depth(s) | median W_count | 10%-90% | median W_pair | median abs. dev. from ref. estimate |",
              "|---:|---|---:|---|---:|---|---:|---:|"]
        for b in sorted(pts["budget_requested"].unique()):
            for d in _design_order(pts[pts["budget_requested"] == b]["design"].unique()):
                g = pts[(pts["budget_requested"] == b) & (pts["design"] == d)]
                L.append(f"| {b} | {d} | {int(g['n_questions'].iloc[0])} | {g['depths'].iloc[0]} | "
                         f"{g['w_count_unclipped'].median():.5f} | [{g['w_count_unclipped'].quantile(.1):.5f}, "
                         f"{g['w_count_unclipped'].quantile(.9):.5f}] | {g['w_pair_unclipped'].median():.5f} | "
                         f"{g['absdev'].median():.5f} |")
        inf = rep[rep["feasible"] == False].drop_duplicates(["design", "budget_requested"])  # noqa: E712
        if len(inf):
            L += ["", "Infeasible (pre-registered, not run): " + "; ".join(
                f"{r.design} @ {r.budget_requested}: {r.infeasible_reason}" for r in inf.itertuples())]
        prim = f"uniform_n{cfg['replay']['uniform_primary_depth']}"
        L += ["", f"## 6. Multidepth vs. uniform (primary baseline `{prim}`)", "",
              "| budget | P(multidepth closer to ref. estimate than primary) | median abs.dev. multidepth | primary | "
              "best-in-hindsight uniform (diagnostic) |", "|---:|---:|---:|---:|---|"]
        verdicts = []
        for b in sorted(pts["budget_requested"].unique()):
            md = pts[(pts["design"] == "multidepth") & (pts["budget_requested"] == b)].set_index("replay_id")
            pr = pts[(pts["design"] == prim) & (pts["budget_requested"] == b)].set_index("replay_id")
            if md.empty or pr.empty:
                continue
            j = md[["absdev"]].rename(columns={"absdev": "absdev_md"}).join(
                pr[["absdev"]].rename(columns={"absdev": "absdev_pr"}), how="inner")
            frac = float((j["absdev_md"] < j["absdev_pr"]).mean())
            uni = pts[(pts["budget_requested"] == b) & pts["design"].str.startswith("uniform_n")]
            best = uni.groupby("design")["absdev"].median().idxmin()
            L.append(f"| {b} | {frac:.2f} | {md['absdev'].median():.5f} | {pr['absdev'].median():.5f} | {best} |")
            diff = abs(md["absdev"].median() - pr["absdev"].median())
            verdicts.append((b, frac, diff))
        if verdicts:
            small = ref_half is not None and all(dv < ref_half for _, _, dv in verdicts)
            closer = all(f > 0.5 for _, f, _ in verdicts)
            farther = all(f < 0.5 for _, f, _ in verdicts)
            fr = ", ".join(f"{f:.2f}@{b}" for b, f, _ in verdicts)
            if small:
                L.append(f"\nAt every feasible budget the gap between the designs' median deviations is smaller "
                         f"than the half-width of the reference interval ({ref_half:.5f}); against this reference "
                         "the designs cannot be ranked.")
            elif closer or farther:
                L.append(f"\nIn these replays the multidepth estimate lands {'closer to' if closer else 'farther from'} "
                         f"the reference estimate than `{prim}` in most replays at every feasible budget ({fr}). "
                         "All replays share one bank and one reference estimate, so this is a descriptive pattern "
                         "for this model pair and task, not a general ranking of designs.")
            else:
                L.append(f"\nThe direction changes across budgets ({fr}); there is no stable empirical advantage "
                         "either way.")
        tail = rep[(rep["interval_method"] == "tail_multiscale") & (rep["feasible"] == True)]  # noqa: E712
        cons = rep[(rep["interval_method"] == "conservative_pair_interval") & (rep["feasible"] == True)]  # noqa: E712
        L += ["", "## 7. Is the conservative tail audit usable at these budgets?", "",
              "| budget | method | design | median width | label distribution | inconsistent flags |",
              "|---:|---|---|---:|---|---:|"]
        for df, name in ((tail, "tail_multiscale"), (cons, "conservative_pair_interval")):
            for (b, d), g in df.groupby(["budget_requested", "design"]):
                labels = g["decision_label"].value_counts(normalize=True).round(2).to_dict()
                L.append(f"| {b} | {name} | {d} | {(g['interval_high'] - g['interval_low']).median():.4f} | "
                         f"{labels} | {int(g['inconsistent_flag'].sum())} |")
        asym = best_case_resolution(cfg["multiscale"]["thresholds"], cfg["multiscale"]["depths_per_model"],
                                    cfg["multiscale"]["h_grid"], alpha)
        L += ["", f"With the pre-registered depths {cfg['multiscale']['depths_per_model']} and h-grid, even infinitely "
              f"many pairs could not push the tail interval's upper end below {asym['min_possible_high']:.4f} or "
              f"its lower end above {asym['max_possible_low']:.4f} (thresholds: {eps**2/4:g} and {eps**2:g}). "
              "Where a label is unreachable, the limit comes from the noise bound beta_j(h) at these depths, not "
              "from the budget."]

    if ctrl is not None:
        L += ["", "## 8. Same-checkpoint control (true W = 0)", "",
              "Two disjoint random halves (16 + 16) of one model's 32 audit rollouts per question act as the two arms. "
              "Only designs with depth <= 16 are possible; the multidepth variant here is control-only "
              f"({cfg['control']['multiscale_depths_per_model']}), not the main design. Replays share one bank, so "
              "this is not an independent type-I error experiment, and it checks only W = 0, not the whole "
              "tolerant null.", "",
              "| bank | design | budget | median naive var. | median W_count | share labelled substantial |",
              "|---|---|---:|---:|---:|---:|"]
        cp = _point_rows(ctrl[ctrl["design"] != "full_control_bank"])
        allrows = ctrl[ctrl["feasible"] == True]  # noqa: E712
        for (bank, d, b), g in cp.groupby(["bank_label", "design", "budget_requested"]):
            lab = allrows[(allrows["bank_label"] == bank) & (allrows["design"] == d) &
                          (allrows["budget_requested"] == b)]["decision_label"]
            share = float(lab.astype(str).str.contains("substantial").mean()) if len(lab) else float("nan")
            L.append(f"| {bank} | {d} | {int(b)} | {g['naive_variance'].median():.5f} | "
                     f"{g['w_count_unclipped'].median():.5f} | {share:.3f} |")
        full = ctrl[ctrl["design"] == "full_control_bank"]
        for f in full.itertuples():
            L.append(f"| {f.bank_label} | full bank (all questions, 16 vs 16) | - | {f.naive_variance:.5f} | "
                     f"{f.w_count_unclipped:.5f} | {f.decision_label} |")

    L += ["", "## 9. Figures", ""] + [f"![{f}](figures/{f}.png)" for f in figs]
    L += ["", "## 10. Scope of these conclusions", "",
          "- One model pair (one base checkpoint and one GRPO checkpoint), one task family, one fixed generation "
          "protocol; a single checkpoint comparison does not isolate the effect of the training algorithm or data.",
          "- The reference pool gives estimates with their own error; it is not ground truth.",
          "- All replays reuse the same audit bank.",
          "- The candidate minimax rates for single-depth vs. multi-depth designs are not verified here; the finite-"
          "budget multiscale procedure does not inherit them.",
          "- Transfer to other task distributions (including negative transfer) is not studied; W > 0 can occur "
          "even when every question improves.", ""]
    paths.report.write_text("\n".join(L), encoding="utf-8")
    log(f"report -> {paths.report}; figures -> {paths.figures}")
