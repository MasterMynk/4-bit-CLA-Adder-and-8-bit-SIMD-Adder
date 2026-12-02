"""Publish registered schematic measurements in the course report."""
import csv
import json

from sim import DATA, SUBMISSION

ROOT = SUBMISSION.parent
RESULTS = SUBMISSION / "template" / "registered_results.tex"


def read_results():
    with (DATA / "dff_characterization.csv").open() as file:
        dff = list(csv.DictReader(file))
    regs = [json.loads((DATA / f"{v}_registered.json").read_text()) for v in ("v0", "v1")]
    assert len(dff) == 33 and all(r["functional"] == "pass" for r in dff)
    assert all(r["functional_vectors"] == 512 for r in regs)
    assert all(r["near_limit_power"]["valid"] and r["common_power"]["valid"] for r in regs)
    assert all(0 < r["pass_ps"] - r["fail_ps"] <= 5 for r in regs)
    assert len({r["common_power"]["period_ps"] for r in regs}) == 1
    return dff, regs


def dff_rows(data):
    metrics = (
        ("Setup, D rising (ps)", "setup_rise_pass_ps", "setup_rise_fail_ps"),
        ("Setup, D falling (ps)", "setup_fall_pass_ps", "setup_fall_fail_ps"),
        ("Hold, D rising (ps)", "hold_rise_pass_ps", "hold_rise_fail_ps"),
        ("Hold, D falling (ps)", "hold_fall_pass_ps", "hold_fall_fail_ps"),
        ("Clock-to-Q, rising (ps)", "cq_rise_ps", None),
        ("Clock-to-Q, falling (ps)", "cq_fall_ps", None),
        ("Q rise time (ps)", "q_rise_ps", None),
        ("Q fall time (ps)", "q_fall_ps", None),
        ("Q high (V)", "q_rise_v", None),
        ("Q low (V)", "q_fall_v", None),
        ("Average cell power (µW)", "power_uW", None),
        ("Clock capacitance, D=0 (fF)", "clk_cap_d0_fF", None),
        ("Clock capacitance, D=1 (fF)", "clk_cap_d1_fF", None),
    )
    prescribed, *loads = data
    assert prescribed["load"] == "inverter"
    by_core = [tuple(r for r in loads if r["load"].startswith(v)) for v in ("v0:", "v1:")]
    assert all(len(r) == 16 for r in by_core)
    for name, key, fail in metrics:
        precision = 0 if fail else 4 if key.endswith("_v") else 2
        convert = lambda n: f"{float(n):.{precision}f}"
        inv = convert(prescribed[key])
        if fail:
            inv += " / " + convert(prescribed[fail])
        ranges = []
        for group in by_core:
            values = [float(row[key]) for row in group]
            low, high = convert(min(values)), convert(max(values))
            ranges.append(low if low == high else f"{low} to {high}")
        yield name, inv, *ranges


def reg_rows(data):
    metrics = (
        ("512-vector check period (ps)", lambda r: r["functional_period_ps"]),
        ("Shortest passing period (ps)", lambda r: r["pass_ps"]),
        ("Adjacent failing period (ps)", lambda r: r["fail_ps"]),
        ("Verified maximum rate (GHz)", lambda r: f"{r['fmax_GHz']:.3f}"),
        ("Worst loaded CLA delay (ps)", lambda r: f'{r["worst_core_path"]["delay_ps"]:.2f}'),
        ("Core + registers at maximum rate (µW)", lambda r: f'{r["near_limit_power"]["core_uW"]:.2f}'),
        ("External clock drive at maximum rate (µW)", lambda r: f'{r["near_limit_power"]["clock_uW"]:.2f}'),
        ("Load supply at maximum rate (µW)", lambda r: f'{r["near_limit_power"]["load_uW"]:.2f}'),
        ("Common passing period (ps)", lambda r: r["common_power"]["period_ps"]),
        ("Core + registers at common rate (µW)", lambda r: f'{r["common_power"]["core_uW"]:.2f}'),
        ("PDP at maximum rate (fJ)", lambda r: f'{r["pdp_fJ"]:.2f}'),
    )
    return [(name, *(get(r) for r in data)) for name, get in metrics]


def table(header, rows, *, tex=False, title=None):
    if tex:
        body = [header, *rows]
        lines = [" & ".join(str(v).replace("µ", r"\(\mu\)").replace("−", "-") for v in row) + r" \\"
                 for row in body]
        return "\n".join([
            r"\begin{table}[H]\centering\small",
            rf"\caption{{{title}}}",
            r"\begin{tabular}{@{}l" + "r" * (len(header) - 1) + r"@{}}",
            r"\toprule", lines[0], r"\midrule", *lines[1:], r"\bottomrule",
            r"\end{tabular}", r"\end{table}",
        ])
    return "\n".join([
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |",
        *("| " + " | ".join(str(v) for v in row) + " |" for row in rows),
    ])


def main():
    dff, regs = read_results()
    dff_table = list(dff_rows(dff))
    reg_table = reg_rows(regs)
    dff_header = ("Measurement", "Inverter load", "V0 input range", "V1 input range")
    reg_header = ("Measurement", "Registered V0", "Registered V1")
    dff_title = ("DFF characterization at 1.8 V and 27 °C. Inverter setup and hold give "
                 "passing / failing limits. CLA ranges span all eight operand pins and both biases.")
    reg_title = "Registered CLA4 schematic comparison under the same input timing and output loads."
    paths = [r["worst_core_path"] for r in regs]
    path_note = " ".join(
        f"For {r['version'].upper()}, the longest observed path was from "
        f"{p['input'].upper()} to {p['output'].upper()} when (A, B, Cin) changed "
        f"from {p['before']} to {p['after']} in hexadecimal."
        for r, p in zip(regs, paths)
    )
    fail_note = " ".join(
        f"At {r['fail_ps']} ps, {r['version'].upper()} failed to retain "
        f"{r['first_failure']['signal'].upper()} for vector {r['first_failure']['state']}."
        for r in regs
    )
    v0, v1 = regs
    speed = 100 * (v1["fmax_GHz"] / v0["fmax_GHz"] - 1)
    power = 100 * (1 - v1["common_power"]["core_uW"] / v0["common_power"]["core_uW"])
    comparison = (f"V1 ran {speed:.1f}% faster at its highest passing clock rate "
                  f"and drew {power:.1f}% less core-plus-register power at the common rate.")
    notes = "\n\n".join((path_note, fail_note, comparison))
    limits_tex = [
        r"\begin{figure}[H]\centering",
        r"\includegraphics[width=\linewidth]{plots/cla4_registered_limits.png}",
        r"\caption{The same capture replayed at the adjacent passing and failing periods. Time zero is the rising capture edge. In both failing cases Q drops during the high phase, although the expected result is unchanged.}",
        r"\end{figure}",
    ] if (SUBMISSION / "plots" / "cla4_registered_limits.png").is_file() else []
    tex = "\n\n".join([
        table(dff_header, dff_table, tex=True, title=dff_title.replace("27 °C", r"\qty{27}{\degreeCelsius}")),
        r"\begin{figure}[H]\centering",
        r"\includegraphics[width=.95\linewidth]{plots/dff_characterization.png}",
        r"\caption{DFF setup, hold and clock-to-Q at the 50\% crossings. Setup uses the last valid transition toward the captured value. Hold moves the transition away from it.}",
        r"\end{figure}",
        r"\subsection{Registered V0 and V1}",
        r"\input{template/registered_method.tex}",
        table(reg_header, reg_table, tex=True, title=reg_title),
        notes.replace("%", r"\%"),
        r"\begin{figure}[H]\centering",
        r"\includegraphics[width=\linewidth]{plots/cla4_registered_capture.png}",
        r"\caption{Worst observed loaded CLA path in each variant at the conservative period. Vertical lines show the launch and capture edges. The shaded interval marks core pin-to-output delay.}",
        r"\end{figure}", *limits_tex, "",
    ])
    RESULTS.write_text(tex)
    report = ROOT / "Report.md"
    previous = report.read_text()
    begin, end = "<!-- registered-results -->", "<!-- /registered-results -->"
    prefix, rest = previous.split(begin, 1)
    _, suffix = rest.split(end, 1)
    md = "\n\n".join([
        dff_title, table(dff_header, dff_table),
        "![DFF boundary waveforms](submission/plots/dff_characterization.png)",
        "## Registered V0 and V1",
        "The two schematics share the DFF banks and output loads. A and B launch on the rising "
        "clock edge. Cin reaches 50% 100 ps after launch and each result is captured on the next edge. "
        "The timing sweep requires settling within 10% of the rail by 80% of the capture cycle "
        "and checks the transition count. Power is averaged over the second group of 512 "
        "cycles. The clock and load supplies are measured separately. PDP uses core-plus-register "
        "power at the maximum verified rate and the worst observed loaded CLA delay.",
        table(reg_header, reg_table), notes,
        "![Registered V0 and V1 timing](submission/plots/cla4_registered_capture.png)",
        *(["![Adjacent passing and failing captures](submission/plots/cla4_registered_limits.png)"] if limits_tex else []),
        "[Full DFF load sweep](submission/ngspice_data/registered_adder/dff_characterization.csv) · "
        "[V0 period sweep](submission/ngspice_data/registered_adder/v0_period_sweep.csv) · "
        "[V1 period sweep](submission/ngspice_data/registered_adder/v1_period_sweep.csv)",
    ])
    report.write_text(prefix + begin + "\n" + md + "\n" + end + suffix)


if __name__ == "__main__":
    main()
