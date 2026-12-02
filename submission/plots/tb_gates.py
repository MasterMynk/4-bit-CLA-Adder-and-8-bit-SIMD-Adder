import argparse
from pathlib import Path

import numpy as np
from matplotlib import pyplot as plt

from plot_title import spice_plot_title


GATE_INPUTS = {
    "nand2": "ab", "nand3": "abc", "nand4": "abcd", "nand5": "abcde",
    "nor2": "ab", "xor2": "ab",
}
PLOT_DIR = Path(__file__).resolve().parent
DATA_DIR = PLOT_DIR.parent / "ngspice_data"
THRESHOLD = 0.9


def plot_gate(gate):
    pins = GATE_INPUTS[gate]
    n_inputs = len(pins)
    data_path = DATA_DIR / f"tb_{gate}.dat"
    measurement_path = DATA_DIR / f"tb_{gate}_measurements.dat"
    # Skip the source voltages and plot the inputs at the gate pins.
    columns = (0, *range(1 + n_inputs, 2 + 2 * n_inputs))
    time, *voltages = np.loadtxt(data_path, skiprows=1, usecols=columns, unpack=True)
    time_ns = time * 1e9
    cases = np.genfromtxt(
        measurement_path, names=True, dtype="U3,U5,U5,f8,f8,f8"
    )

    fig, axes = plt.subplots(
        n_inputs + 1, 1, sharex=True, figsize=(13, 2.4 * (n_inputs + 1)),
        layout="constrained",
    )
    ax_y = axes[-1]
    for ax, pin, voltage in zip(axes, pins + "y", voltages):
        color = "#3498db" if pin == "y" else "#e67e22"
        ax.plot(time_ns, voltage, color=color, linewidth=2)
        ax.set(xlabel="Time (ns)", ylabel=rf"$V_{pin.upper()}$ (V)",
               yticks=[0, THRESHOLD, 1.8], ylim=(-0.15, 2.05))
        ax.tick_params(axis="x", labelbottom=True)
    ax_y.set(xlim=(time_ns[0], time_ns[-1]), ylim=(-0.15, 3.25))

    starts = cases["trig"] * 1e9
    ends = cases["targ"] * 1e9
    guide_color = "#bdc3c7"
    for ax in axes:
        ax.vlines(np.r_[starts, ends], *ax.get_ylim(), color=guide_color,
                  linestyles=":", linewidth=0.8, alpha=0.65)

    if gate == "xor2":
        # Exactly one input changes per measured XOR transition.
        trigger_pins = np.array([
            next(i for i, (old, new) in enumerate(zip(before, after)) if old != new)
            for before, after in zip(cases["from_state"], cases["to_state"])
        ])
    else:
        # The lowest NAND input or the highest NOR input sets the trigger.
        input_levels = [np.interp(starts, time_ns, trace) for trace in voltages[:-1]]
        select_trigger = np.argmax if gate == "nor2" else np.argmin
        trigger_pins = select_trigger(input_levels, axis=0)
    for pin_index, ax in enumerate(axes[:-1]):
        markers = starts[trigger_pins == pin_index]
        ax.scatter(markers, np.full_like(markers, THRESHOLD), color=guide_color, s=13, zorder=3)
    ax_y.scatter(ends, np.full_like(ends, THRESHOLD), color=guide_color, s=13, zorder=3)

    worst_delays = []
    for direction, label, height in (
        ("phl", r"$t_{\mathrm{PHL}}$", 2.02),
        ("plh", r"$t_{\mathrm{PLH}}$", 2.58),
    ):
        matching_cases = cases[cases["direction"] == direction]
        worst = matching_cases[np.argmax(matching_cases["delay"])]
        start, end = worst["trig"] * 1e9, worst["targ"] * 1e9
        delay = worst["delay"] * 1e12
        worst_delays.append(delay)
        ax_y.hlines(height, start, end, color=guide_color, linewidth=1)
        anchor = (start + end) / 2
        align_left = anchor < (time_ns[0] + time_ns[-1]) / 2
        ax_y.annotate(
            f"{worst['from_state']} → {worst['to_state']}\n{label} = {delay:.2f} ps",
            xy=(anchor, height), xytext=(4 if align_left else -4, 3), textcoords="offset points",
            ha="left" if align_left else "right", va="bottom", color=guide_color, fontsize=9,
        )

    heading = spice_plot_title(f"testbenches/tb_{gate}.cir")
    fig.suptitle(heading + "\n" + rf"Transient response ($t_p$ = {max(worst_delays):.2f} ps)")
    fig.savefig(PLOT_DIR / f"tb_{gate}.png")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Plot CMOS gate transient timing measurements.")
    parser.add_argument("gate", nargs="?", choices=GATE_INPUTS,
                        help="gate to plot (default is all gates)")
    args = parser.parse_args()

    plt.style.use("dark_background")
    with plt.rc_context({"axes.grid": True, "grid.alpha": 0.2}):
        for gate in [args.gate] if args.gate else GATE_INPUTS:
            plot_gate(gate)


if __name__ == "__main__":
    main()
