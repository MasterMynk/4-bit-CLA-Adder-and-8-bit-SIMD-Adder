"""Publish the benchmark winner and format the saved comparison for the report."""
import argparse
import csv
import json

import numpy as np
from matplotlib import pyplot as plt

import benchmark as bench
from cla4_cells import emit
from cla4_tg_analysis import inspect_overlap
from plot_title import spice_plot_title


DATA = bench.DATA
SUBMISSION = bench.SUBMISSION
HERE = bench.HERE
ROOT = SUBMISSION.parent
LABELS = {
    "v0": "V0 static CMOS",
    "tg_reference": "TG sum only",
    "conventional": "XOR2 and NAND2",
    "aoi22": "Asymmetric AOI22",
    "nor_aoi21": "NOR2 and AOI21",
    "shared": "Shared NAND2",
    "or_carry": "Separate OR and XOR",
}
SUITES = {"single": "Single-input", "random": "Multi-input", "mandated": "Carry-in vectors"}


def results(name):
    return json.loads((DATA / f"{name}.json").read_text())


def display_name(label):
    if label in LABELS:
        return LABELS[label]
    pieces = label.split("_")
    if pieces[1] in ("prior", "logical"):
        seed = "alternate" if pieces[1] == "prior" else "stack scaled"
        return f"{pieces[0].capitalize()} sized ({seed}, {int(pieces[2])})"
    return f"{pieces[0].capitalize()} / {LABELS['_'.join(pieces[1:])]}"


def paragraphs(nominal, finalists, validation, overlap):
    v0, tg = nominal[:2]
    chosen = finalists[0]
    label = chosen["label"]
    cfg = chosen["configuration"]
    carry, pg, _ = cfg["architecture"]
    gain = 100 * (1 - chosen["delay_ps"] / v0["delay_ps"])
    tg_gain = 100 * (1 - chosen["delay_ps"] / tg["delay_ps"])
    worst_final = max((r for r in validation if r["label"] == label), key=lambda r: r["delay_ps"])
    worst_v0 = max((r for r in validation if r["label"] == "v0"), key=lambda r: r["delay_ps"])
    extended_gain = 100 * (1 - worst_final["delay_ps"] / worst_v0["delay_ps"])
    pg_name = LABELS[pg]
    original_grouped = next(r for r in nominal if r["label"] == "grouped_conventional")
    original_expanded = next(r for r in nominal if r["label"] == "expanded_conventional")
    improvement = f"{abs(extended_gain):.1f}% {'lower' if extended_gain >= 0 else 'higher'}"
    worst_source = worst_final["worst"]
    old = bench.unpack(worst_source["before"])
    new = bench.unpack(worst_source["after"])
    words = f"({old[0]:X}, {old[1]:X}, {old[2]}) to ({new[0]:X}, {new[1]:X}, {new[2]})"
    baseline_case = worst_v0["worst"]
    baseline_old = bench.unpack(baseline_case["before"])
    baseline_new = bench.unpack(baseline_case["after"])
    sizing_note = (
        " The final C2 NAND2 uses two 11-lambda NMOS devices and "
        "11- and 12-lambda PMOS devices."
        if label == "grouped_prior_19" else ""
    )
    mandated_csv = DATA / "validation" / f"{label}_mandated_0000.csv"
    with mandated_csv.open() as stream:
        mandated = list(csv.DictReader(stream))
    pin_limits = [max(float(row["pin_ps"]) for row in mandated
                      if row["pin_ps"] and int(row["after"]) & 1 == new_cin)
                  for new_cin in (1, 0)]
    return [
        f"With conventional PG logic, grouping the carry network cut delay from "
        f"{original_expanded['delay_ps']:.2f} to {original_grouped['delay_ps']:.2f} ps.",
        f"At a 5 ps maximum timestep, {carry} carry with {pg_name} gave "
        f"the shortest delay after sizing, {chosen['delay_ps']:.2f} ps. "
        f"That is {gain:.1f}% lower than V0 and {tg_gain:.1f}% lower than TG-only."
        f"{sizing_note}",
        f"The optimized adder's worst source-to-output delay over the extended tests was "
        f"{worst_final['delay_ps']:.2f} ps, {improvement} than V0. "
        f"{worst_source['output'].upper()} set the limit when (A, B, Cin) "
        f"went from {words} in hexadecimal. "
        f"With fixed operands, worst pin-to-output delays were "
        f"{pin_limits[0]:.2f} ps for rising carry-in and {pin_limits[1]:.2f} ps for falling carry-in. "
        f"The TG overlap check flagged {overlap['count']} intervals over the original 68 "
        f"transitions, lasting up to {overlap['longest_ps']:.0f} ps and reaching "
        f"{overlap['peak_ua']:.2f} microamperes in the weaker branch.",
        "All measurements come from NGSPICE runs on this project's netlists. "
        f"Over the 68 transitions in Section 3, V0 took up to {v0['pin_delay_ps']:.2f} ps "
        f"from the adder pin and {v0['delay_ps']:.2f} ps from the source before the drivers. "
        f"The extended suite found a slower V0 case when (A, B, Cin) changed from "
        f"({baseline_old[0]:X}, {baseline_old[1]:X}, {baseline_old[2]}) to "
        f"({baseline_new[0]:X}, {baseline_new[1]:X}, {baseline_new[2]}) in hexadecimal. "
        f"The {baseline_case['input'].upper()} to {baseline_case['output'].upper()} path took "
        f"{baseline_case['pin_ps']:.2f} ps from the adder pin and "
        f"{worst_v0['delay_ps']:.2f} ps from the source."
    ]


def detail(winner):
    cell = bench.cell_for(**winner["configuration"])
    cases = bench.timing_cases()
    netlist, _, name, extra = cell
    diagnostics = [*(f"v(xdut.p{i})" for i in range(4)),
                   *(f"v(xdut.c{i})" for i in range(1, 4))]
    for bit in range(4):
        path = f"xdut.xsum.xsum{bit}"
        diagnostics += [f"v({path}.pb)", f"v({path}.cb)",
                        *(f"@m.{path}.{mos}[id]" for mos in ("mn0", "mp0", "mn1", "mp1"))]
    data = bench.run_spice(netlist, bench.transient(cases, 5),
                          [*(f"v({node})" for node in (*bench.INPUTS, *bench.OUTPUTS)),
                           *diagnostics], name=name, extra=extra)
    time, signals = data[:, 0] * 1e9, data[:, 1:].T
    events, _ = inspect_overlap(time, signals[:9], signals[9:14], signals[14:])
    overlap = dict(count=len(events),
                   longest_ps=max(((e.end_ns - e.start_ns) * 1e3 for e in events), default=0),
                   peak_ua=max((e.peak_ua for e in events), default=0))
    overlap["configuration"] = winner["configuration"]
    bench.write_json(DATA / "final_overlap.json", overlap)
    if events:
        bench.write_csv(DATA / "final_overlap.csv", [e._asdict() for e in events])

    worst = bench.summarize(bench.measure(data[:, :15], cases))["worst"]
    case = cases[worst["case"]]
    # Overlay the physical DUT-pin signal with the ideal PWL source voltage.
    source_time = case.edge_ns + bench.EDGE_NS / 2
    delta = time - source_time
    window = (delta > -.25) & (delta < worst["delay_ps"] / 1e3 + .35)
    input_pin = bench.INPUTS.index(worst["input"])
    output_pin = bench.OUTPUTS.index(worst["output"])
    bit_weights = (32, 64, 128, 256, 2, 4, 8, 16, 1)
    old = bool(bench.pack(case.before) & bit_weights[input_pin])
    source = np.clip((time - case.edge_ns) / bench.EDGE_NS, 0, 1)
    if old:
        source = 1 - source
    plt.style.use("dark_background")
    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(9, 4.4), layout="constrained")
    axes[0].plot(delta[window], bench.VDD * source[window], color="#e67e22", label="Source")
    axes[0].plot(delta[window], signals[input_pin, window], color="#b4c3d0", label="DUT pin")
    axes[0].legend(loc="lower right", frameon=False)
    axes[1].plot(delta[window], signals[9 + output_pin, window], color="#3498db")
    for ax, label in zip(axes, (worst["input"], worst["output"])):
        ax.axvline(0, color="0.7", linestyle=":", linewidth=1)
        ax.axvline(worst["delay_ps"] / 1e3, color="0.7", linestyle=":", linewidth=1)
        ax.set(ylabel=f"{label.upper()} (V)", yticks=[0, .9, 1.8], ylim=(-.1, 2.05))
    axes[0].scatter(0, .9, color="0.8", s=21, zorder=3)
    axes[1].scatter(worst["delay_ps"] / 1e3, .9, color="0.8", s=21, zorder=3)
    axes[1].set_xlabel("Time from source crossing (ns)")
    heading = spice_plot_title("testbenches/tb_cla4_optimized_delay.cir")
    fig.suptitle(f"{heading}\nOptimized CLA4 · {worst['delay_ps']:.2f} ps source-to-output")
    fig.savefig(SUBMISSION / "plots" / "tb_cla4_final_delay.png", dpi=180)
    plt.close(fig)
    return overlap


def deploy(chosen):
    cfg = chosen["configuration"]
    if cfg["archived"]:
        (HERE / "cla4.cir").write_text('.include "cla4_tg_reference.cir"\n')
        return
    code, _, _, _ = emit(cfg["architecture"], cfg["edits"], cfg["historical"])
    definitions, top = code.split(".subckt CLA4_OPT ", 1)
    (HERE / "sized_cells.inc").write_text(definitions.rstrip() + "\n")
    (HERE / "cla4.cir").write_text(
        "* Selected by the CLA4 benchmark. Bit order is least significant first.\n"
        '.include "../gates/not.cir"\n'
        '.include "sized_cells.inc"\n\n'
        f".subckt CLA4_OPT {top}"
    )


def table(headers, rows, tex=False):
    if tex:
        spec = "l" + "r" * (len(headers) - 1)
        latex_rows = [" & ".join(map(str, row)) + r" \\" for row in rows]
        return "\n".join([r"\begin{tabular}{" + spec + "}", r"\toprule",
                          " & ".join(headers) + r" \\", r"\midrule",
                          *latex_rows, r"\bottomrule", r"\end{tabular}"])
    return "\n".join(["| " + " | ".join(headers) + " |",
                      "| " + " | ".join(["---"] + ["---:"] * (len(headers) - 1)) + " |",
                      *["| " + " | ".join(map(str, row)) + " |" for row in rows]])


def make_tables(nominal, finalists, validation):
    chosen = finalists[0]
    names = {
        row["label"]: display_name(row["label"])
        for row in [*nominal, *finalists]
    }
    if not chosen["configuration"]["archived"]:
        names[chosen["label"]] = "Optimized CLA4"
    comparisons = []
    for pg in bench.PG_OPTIONS:
        expanded, grouped = [next(r for r in nominal if r["label"] == f"{carry}_{pg}")
                             for carry in ("expanded", "grouped")]
        comparisons.append((LABELS[pg], f"{expanded['delay_ps']:.2f}", f"{grouped['delay_ps']:.2f}"))
    metrics = []
    counted = set()
    for row in [*nominal, *finalists]:
        if row["label"] in counted:
            continue
        counted.add(row["label"])
        metrics.append((names[row["label"]], row["transistors"], row["width_lambda"],
                        f"{row['pin_delay_ps']:.2f}", f"{row['delay_ps']:.2f}",
                        f"{row['power_mw']:.4f}", f"{row['pdp_fj']:.1f}",
                        f"{row['edp_fj_ps'] / 1000:.2f}"))
    checks = []
    for row in validation:
        checks.append((names[row["label"]], SUITES[row["suite"]], row["count"],
                       f"{row['pin_delay_ps']:.2f}", f"{row['delay_ps']:.2f}",
                       f"{row['settling_ps']:.2f}", row["glitches"]))
    return comparisons, metrics, checks


def update_report(nominal, finalists, validation, overlap):
    comparisons, metrics, checks = make_tables(nominal, finalists, validation)
    arch_headers = ("PG circuit", "Expanded (ps)", "Grouped (ps)")
    metric_headers = ("Design", "MOS", "Width", "Pin delay", "Source delay", "Power", "PDP", "EDP")
    check_headers = ("Design", "Vectors", "Count", "Pin delay", "Source delay", "Settling", "Glitches")
    notes = paragraphs(nominal, finalists, validation, overlap)
    suites = (
        "The extended tests use directed single-bit walks in batches of 128, 512 distinct "
        "multi-input transitions (seed 2026122004), and four fixed-operand carry-in edges. "
        "Each batch starts at its first vector's DC operating point. Consecutive tested edges "
        "are at least 3 ns apart, with a separate 3 ns setup interval when the next starting "
        "vector differs from the preceding result."
    )
    md = "\n\n".join([
        "## Architecture and Sizing Results",
        table(arch_headers, comparisons), notes[0], notes[1],
        "Width is in units of λ, delays are in ps, power is in mW, PDP is in fJ and EDP is in fJ·ns.",
        table(metric_headers, metrics),
        "## Extended Verification",
        suites, notes[3], notes[2],
        "Delays and settling times are in ps. Settling is measured from the source crossing.",
        table(check_headers, checks),
        "![Final optimized CLA4 timing waveform](submission/plots/tb_cla4_final_delay.png)",
        "Original 68-transition suite, vector 15 (one-based). The sequence starts at "
        "(A, B, Cin) = (F, 0, 0) in hexadecimal and reaches (0, E, 1) → (0, F, 1) "
        "at the 67 ns source edge.",
    ])
    latex = "\n\n".join([
        r"\subsection{Architecture and Sizing Results}",
        r"\begin{table}[H]\centering",
        r"\caption{Maximum source-to-output delay across the five PG options.}",
        table(arch_headers, comparisons, tex=True), r"\end{table}",
        *(p.replace("%", r"\%").replace(" lambda", r"~$\lambda$").replace("-lambda", r"~$\lambda$")
          for p in notes[:2]),
        r"\begin{table}[H]\centering\small",
        r"\caption{Schematic measurements over the 68 transitions. Total width is in $\lambda$, delays in ps, power in mW, PDP in fJ and EDP in fJ\,ns.}",
        r"\resizebox{\linewidth}{!}{%" + "\n" + table(metric_headers, metrics, tex=True) + "}",
        r"\end{table}",
        r"\subsection{Extended Verification}",
        suites,
        notes[3].replace("Section 3", r"Section~\ref{sec:cla4-static}"),
        r"\Needspace{6\baselineskip}",
        notes[2].replace("%", r"\%").replace(" microamperes", r"~$\mu\mathrm{A}$"),
        r"\begin{table}[H]\centering\small",
        r"\caption{Worst pin-to-output delay, source-to-output delay, and rail settling by workload. Times are in ps. Settling is measured from the source crossing.}",
        r"\label{tab:cla4-extended-timing}",
        table(check_headers, checks, tex=True),
        r"\end{table}",
        r"\begin{figure}[H]\centering",
        r"\includegraphics[width=0.78\linewidth]{plots/tb_cla4_final_delay.png}",
        r"\caption{Final CLA4, original 68-transition suite, vector 15 (one-based). The sequence starts at \((A,B,C_0)=(\mathtt{F},\mathtt{0},0)\) and reaches \((\mathtt{0},\mathtt{E},1)\to(\mathtt{0},\mathtt{F},1)\) at the \qty{67}{\nano\second} source edge. The markers show the source and output crossings.}",
        r"\label{fig:cla4-final-68}",
        r"\end{figure}",
    ])
    for path, block, begin, end in (
        (ROOT / "Report.md", md, "<!-- cla4-results -->", "<!-- /cla4-results -->"),
        (SUBMISSION / "Report.tex", latex, "% cla4-results", "% /cla4-results"),
    ):
        text = path.read_text()
        prefix, body = text.split(begin, 1)
        _, suffix = body.split(end, 1)
        path.write_text(f"{prefix}{begin}\n{block}\n{end}{suffix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("detail", "publish"))
    args = parser.parse_args()
    finalists = results("finalists")
    chosen = finalists[0]
    if args.stage == "detail":
        print(detail(chosen))
        return
    validation = results("validation")
    for label in {"v0", "tg_reference", chosen["label"]}:
        counts = {row["suite"]: row["count"] for row in validation if row["label"] == label}
        if counts != {"single": 4608, "random": 512, "mandated": 4}:
            raise ValueError(f"{label} has incomplete final verification: {counts}")
    sizing = [json.loads(p.read_text()) for p in sorted((DATA / "sizing").glob("*.json"))]
    if len(sizing) != 80:
        raise ValueError(f"Expected 80 completed sizing trials, got {len(sizing)}")
    overlap_file = DATA / "final_overlap.json"
    overlap = results("final_overlap") if overlap_file.exists() else {}
    if overlap.get("configuration") != chosen["configuration"]:
        overlap = detail(chosen)
    deploy(chosen)
    update_report(results("architectures"), finalists, validation, overlap)
    print(f"Published {chosen['label']}")


if __name__ == "__main__":
    main()
