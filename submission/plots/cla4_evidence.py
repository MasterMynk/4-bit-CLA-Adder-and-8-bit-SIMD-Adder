"""Check the selected schematic and replay the limiting single-input transition."""
from concurrent.futures import ThreadPoolExecutor
import csv
from pathlib import Path
import sys

import numpy as np
from matplotlib import pyplot as plt

from plot_title import spice_plot_title
from tb_cla4_static import INPUTS, OUTPUTS, THRESHOLD, Transition, check_function

PLOTS = Path(__file__).resolve().parent
ADDER = PLOTS.parent / "netlists" / "optimized_adder"
sys.path.insert(0, str(ADDER))
import benchmark as bench


def representative_vectors():
    check_function("tb_cla4_final")
    data = np.loadtxt(bench.DATA.parent / "tb_cla4_final_func.dat", skiprows=1)
    states = ((0, 0, 0), (5, 3, 0), (9, 15, 1), (9, 13, 1), (15, 0, 1))

    def word(levels):
        return sum((int(voltage >= THRESHOLD) << i) for i, voltage in enumerate(levels))

    path = bench.DATA / "selected_dc_examples.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("A_hex", "B_hex", "Cin", "P_hex", "Gbar_hex", "C4_C3_C2_C1", "S_hex"))
        for state in states:
            row = data[bench.pack(state)]
            a, b, cin = state
            assert int(row[0]) == bench.pack(state)
            s, p, gbar = (word(row[i:i + 4]) for i in (10, 15, 19))
            c = word([*row[23:26], row[14]])
            writer.writerow((f"{a:X}", f"{b:X}", cin, f"{p:X}", f"{gbar:X}", f"{c:04b}", f"{s:X}"))
    print(path)


def replay(cell, cases):
    signals = (*INPUTS, *OUTPUTS, "b1_src")
    data = bench.simulate(cell, bench.transient(cases, 5), signals)
    measurements = bench.measure(data[:, :1 + len(INPUTS) + len(OUTPUTS)], cases)
    row = next(row for row in reversed(measurements)
               if row["case"] == len(cases) - 1 and row["output"] == "s3")
    edge = cases[-1].edge_ns
    t = (data[:, 0] * 1e9 - edge) * 1e3
    mask = (t >= -125) & (t <= 1050)
    return row, t[mask], data[mask][:, [-1, 1 + INPUTS.index("b1"), 1 + len(INPUTS) + OUTPUTS.index("s3")]]


def extended_timing():
    history = bench.final_cases("single", 1152, 1206)
    case = history[-1]
    assert (case.before, case.after) == ((9, 15, 1), (9, 13, 1))
    isolated = [Transition(1, case.before, case.after)]
    circuit = bench.wrap_includes(ADDER / "cla4.cir")
    cell = (circuit, {}, "CLA4_OPT", "* inverter included by selected core")
    with ThreadPoolExecutor(max_workers=2) as workers:
        replays = list(workers.map(lambda cases: replay(cell, cases), (history, isolated)))

    plt.style.use("dark_background")
    figure, axes = plt.subplots(2, 1, sharex=True, figsize=(10, 5), layout="constrained")
    figure.suptitle(spice_plot_title("testbenches/tb_cla4_optimized_delay.cir"))
    path = bench.DATA / "extended_timing_replay.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("history", "initial_state", "edge_ns", "pin_ps", "source_ps"))
        for ax, history_name, cases, (row, time, traces) in zip(
            axes, ("Cases 1152–1205", "Isolated edge"), (history, isolated), replays
        ):
            source = bench.EDGE_NS * 500
            out = source + row["delay_ps"]
            pin = out - row["pin_ps"]
            for label, color, trace in zip(
                ("B1 source", "B1 adder pin", "S3"), ("#e67e22", "#dadce0", "#57acd8"), traces.T
            ):
                ax.plot(time, trace, color=color, label=label)
            for crossing in (source, pin, out):
                ax.axvline(crossing, color="0.65", linestyle=":", linewidth=.8)
                ax.scatter(crossing, THRESHOLD, color="0.85", s=12, zorder=3)
            ax.legend(loc="upper right", frameon=False, ncols=3, fontsize=8)
            ax.set(title=f"{history_name}   •   pin {row['pin_ps']:.2f} ps   •   source {row['delay_ps']:.2f} ps",
                   ylabel="Voltage (V)", yticks=[0, .9, 1.8], ylim=(-.1, 2.3))
            writer.writerow((history_name, cases[0].before, cases[-1].edge_ns,
                             f"{row['pin_ps']:.6f}", f"{row['delay_ps']:.6f}"))
    axes[-1].set_xlabel("Time from start of B1 source edge (ps)")
    figure.savefig(PLOTS / "tb_cla4_extended_delay.png", dpi=180)
    plt.close(figure)
    print(path)


if __name__ == "__main__":
    representative_vectors()
    extended_timing()
