import numpy as np
from matplotlib import pyplot as plt
from pathlib import Path

data_fp = Path.cwd() / "submission" / "ngspice_data" / "fo4_delay.dat"

t, _, _, vB, vC, _ = np.loadtxt(
    data_fp, skiprows=1, unpack=True
)
measurements = np.genfromtxt(data_fp.with_name("fo4_delay_measurements.dat"), names=True)
t_ns = t * 1e9

plt.style.use("dark_background")
with plt.rc_context({
    "axes.grid": True,
    "axes.titlepad": 12,
    "grid.alpha": 0.2,
    "savefig.format": "png",
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.3,
}):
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
        start = measurements[f"{name}_trig"].item() * 1e9
        end = measurements[f"{name}_targ"].item() * 1e9
        duration = measurements[name].item() * 1e12
        ax.vlines([start, end], levels, height, color=color, linestyles=":", linewidth=1)
        ax.scatter([start, end], levels, color=color, s=14, zorder=3)
        ax.hlines(height, start, end, color=color, linewidth=1)
        ax.annotate(f"{label} = {duration:.2f} ps", xy=(end, height),
                    xytext=(5, 0), textcoords="offset points", color=color,
                    va="center")

    ax.set_title("FO4 Inverter Chain -- Transient Response")
    ax.set_xlabel("Time (ns)")
    ax.set_ylabel("Voltage (V)")
    fig.savefig("submission/plots/fo4_delay.png")

margin = 0.001
if (measurements["tphl"] - measurements["tplh"])*1e12 > margin:
    print("Decrease K")
if (measurements["tphl"] - measurements["tplh"])*1e12 < -margin:
    print("Increase K")