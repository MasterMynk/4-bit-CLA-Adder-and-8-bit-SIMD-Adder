import numpy as np
from matplotlib import pyplot as plt
from pathlib import Path

from plot_title import spice_plot_title

PLOT_DIR = Path(__file__).resolve().parent
DATA_DIR = PLOT_DIR.parent / "ngspice_data"


def plot_fo4(dataset, output):
    data_fp = DATA_DIR / f"{dataset}.dat"
    t, vB, vC = np.loadtxt(data_fp, skiprows=1, usecols=(0, 3, 4), unpack=True)
    timing = np.genfromtxt(DATA_DIR / f"{dataset}_measurements.dat", names=True)
    t_ns = t * 1e9
    fig, ax = plt.subplots(figsize=(12, 5), layout="constrained")
    ax.plot(t_ns, vB, color="#e67e22", linewidth=2, label=r"$V_B$")
    ax.plot(t_ns, vC, color="#3498db", linewidth=2, label=r"$V_C$")
    ax.set(xlim=(t_ns[0], t_ns[-1]), ylim=(-0.15, 2.8), yticks=[0, 0.9, 1.8])
    ax.legend(loc="center", ncol=2)

    for name, label, levels, height, color in (
        ("tphl", r"$t_{\mathrm{PHL}}$", (0.9, 0.9), 2.49, "#bdc3c7"),
        ("tfall", r"$t_{\mathrm{fall}}$", (1.62, 0.18), 2.13, "#95a5a6"),
        ("tplh", r"$t_{\mathrm{PLH}}$", (0.9, 0.9), 2.49, "#bdc3c7"),
        ("trise", r"$t_{\mathrm{rise}}$", (0.18, 1.62), 2.13, "#95a5a6"),
    ):
        start = timing[f"{name}_trig"].item() * 1e9
        end = timing[f"{name}_targ"].item() * 1e9
        duration = timing[name].item() * 1e12
        ax.vlines([start, end], levels, height, color=color, linestyles=":", linewidth=1)
        ax.scatter([start, end], levels, color=color, s=14, zorder=3)
        ax.hlines(height, start, end, color=color, linewidth=1)
        right_edge = end > t_ns[-1] / 2
        ax.annotate(f"{label} = {duration:.2f} ps", xy=(start if right_edge else end, height),
                    xytext=(-5 if right_edge else 5, 0), textcoords="offset points",
                    ha="right" if right_edge else "left", color=color,
                    va="center")

    fig.suptitle(spice_plot_title("fo4_delay.cir"), fontweight="bold")
    ax.set_title(
        rf"FO4 Inverter Chain -- $K = {timing['ratio']:.4g}$, "
        rf"$W_N = {timing['unit_n']:g}\lambda$, $t_p = {timing['tp'] * 1e12:.2f}$ ps"
    )
    ax.set_xlabel("Time (ns)")
    ax.set_ylabel("Voltage (V)")
    fig.savefig(PLOT_DIR / output)
    plt.close(fig)

    difference_ps = (timing["tphl"] - timing["tplh"]) * 1e12
    if abs(difference_ps) > 0.001:
        adjustment = "Decrease" if difference_ps > 0 else "Increase"
        print(f"{dataset}: {adjustment} K")


plt.style.use("dark_background")
with plt.rc_context({
    "axes.grid": True,
    "axes.titlepad": 12,
    "grid.alpha": 0.2,
    "savefig.format": "png",
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.3,
}):
    plot_fo4("fo4_delay", "fo4_delay_chosen.png")
    plot_fo4("fo4_delay_trial", "fo4_delay.png")
