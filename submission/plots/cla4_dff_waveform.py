"""Plot the directed live-Cin test from the registered CLA VCD."""
from pathlib import Path

from matplotlib import pyplot as plt

PLOTS = Path(__file__).resolve().parent
VCD = PLOTS.parent / "verilog" / "sim" / "cla4_dff.vcd"
NAMES = ("clk", "a", "b", "cin", "sum", "cout")
END_PS = 22000


def read_trace():
    signals = {name: {} for name in NAMES}
    scope, codes = [], {}
    time = 0
    with VCD.open() as stream:
        for line in stream:
            fields = line.split()
            if not fields:
                continue
            if fields[0] == "$scope":
                scope.append(fields[2])
            elif fields[0] == "$upscope":
                scope.pop()
            elif fields[0] == "$var" and scope == ["tb_cla4_dff"] and fields[4] in NAMES:
                codes[fields[3]] = fields[4]
            elif fields[0] == "$enddefinitions":
                break
        for line in stream:
            line = line.strip()
            if line.startswith("#"):
                time = int(line[1:])
                if time > END_PS:
                    break
                continue
            if line.startswith("b"):
                value, code = line[1:].split()
            elif line and line[0] in "01xz":
                value, code = line[0], line[1:]
            else:
                continue
            if code in codes:
                signals[codes[code]][time] = value
    assert all(trace and 0 in trace for trace in signals.values())
    assert signals["cin"][5100] == "1" and signals["cout"][15000] == "1"
    return signals


def main():
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(10, 3.6), layout="constrained")
    fig.suptitle("Mayank-Ajay-Shigaonker-2026122004-question-1-part-III-registered-CLA4")
    signals = read_trace()
    for row, name in enumerate(reversed(NAMES)):
        color = "#58abd7" if name in ("sum", "cout") else "#e67e22"
        values = signals[name]
        times = [*values, END_PS]
        if name in ("a", "b", "sum"):
            ax.hlines([row - .17, row + .17], 0, END_PS / 1000, color=color, alpha=.7)
            for start, stop, value in zip(times, times[1:], values.values()):
                text = "X" if "x" in value else f"{int(value, 2):X}"
                ax.text((start + stop) / 2000, row, text, ha="center", va="center")
                if start:
                    ax.vlines(start / 1000, row - .17, row + .17, color=color, alpha=.7)
        else:
            y = [row + {"0": -.19, "1": .19}.get(v, 0) for v in values.values()]
            ax.step([t / 1000 for t in times], [*y, y[-1]], color=color, where="post")
    for time, label in ((5, "Launch"), (15, "Capture")):
        ax.axvline(time, linestyle=":", color=".7")
        ax.text(time, len(NAMES) - .34, label, ha="center", va="center")
    ax.set(xlim=(0, END_PS / 1000), ylim=(-.4, len(NAMES)),
           xlabel="Time (ns)", yticks=range(len(NAMES)), yticklabels=[v.upper() for v in reversed(NAMES)])
    fig.savefig(PLOTS / "cla4_dff_rtl.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    main()
