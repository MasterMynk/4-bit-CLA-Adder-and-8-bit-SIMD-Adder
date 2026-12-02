"""Plot the same operand pair in both modes of the exhaustive SIMD VCD."""
import argparse
from pathlib import Path

from matplotlib import pyplot as plt


PLOTS = Path(__file__).resolve().parent
SIGNALS = ("a", "b", "cin", "SIMD_MODE", "cout0", "cin_int", "sum", "cout1")
LABELS = ("A", "B", "Cin", "SIMD_MODE", "Low carry", "Upper carry-in", "Sum", "Upper carry-out")
BUSES = {"a", "b", "sum"}
PERIOD_PS = 10000


def read_windows(path, centers):
    """Capture the settled VCD values at three consecutive test vectors."""
    samples = {c + step + PERIOD_PS // 2
               for c in centers for step in (-PERIOD_PS, 0, PERIOD_PS)}
    pending = iter(sorted(samples))
    sample = next(pending)
    scope, codes, values, states = [], {}, {}, {}
    with path.open() as stream:
        for line in stream:
            fields = line.split()
            if not fields:
                continue
            if fields[0] == "$scope":
                scope.append(fields[2])
            elif fields[0] == "$upscope":
                scope.pop()
            elif fields[0] == "$var":
                name = fields[4]
                top = scope == ["tb_simd"] and name != "cin_int"
                upper_input = scope == ["tb_simd", "dut"] and name == "cin_int"
                if name in SIGNALS and (top or upper_input):
                    codes[fields[3]] = name
            elif fields[0] == "$enddefinitions":
                break
        if set(codes.values()) != set(SIGNALS):
            raise ValueError("Expected SIMD signals were not found in the VCD")
        for line in stream:
            if line.startswith("#"):
                time = int(line[1:])
                while sample is not None and time > sample:
                    states[sample] = tuple(int(values[name], 2) for name in SIGNALS)
                    sample = next(pending, None)
                if sample is None:
                    break
                continue
            if line.startswith("b"):
                value, code = line[1:].split()
            elif line[0] in "01xz":
                value, code = line[0], line[1:].strip()
            else:
                continue
            if code in codes:
                values[codes[code]] = value
    if states.keys() != samples:
        raise ValueError("VCD ended before the selected samples")
    return [[states[c + step + PERIOD_PS // 2] for step in (-PERIOD_PS, 0, PERIOD_PS)]
            for c in centers]


def plot(vcd):
    # Testbench indexing is (mode, Cin, A, B) and each vector lasts 10 ns.
    centers = [(mode * 2 * 256**2 + 256**2 + 255 * 256) * PERIOD_PS for mode in (0, 1)]
    windows = read_windows(vcd, centers)
    expected = [(255, 0, 1, 0, 1, 1, 0, 1), (255, 0, 1, 1, 1, 0, 240, 0)]
    if [window[1] for window in windows] != expected:
        raise ValueError(f"Unexpected mode results: {[window[1] for window in windows]}")

    plt.style.use("dark_background")
    for mode, (center, window) in enumerate(zip(centers, windows)):
        fig, ax = plt.subplots(figsize=(8, 3.1), layout="constrained")
        fig.suptitle("Mayank-Ajay-Shigaonker-2026122004-question-1-part-III-SIMD")
        ax.axvspan(0, 10, color="#4586a5", alpha=0.22)
        ax.axvline(5, color="#bdc3c7", linestyle=":", linewidth=1)
        for i, (name, levels) in enumerate(zip(SIGNALS, zip(*window))):
            row = len(SIGNALS) - 1 - i
            color = "#e67e22" if i < 4 else "#57acd8"
            if name in BUSES:
                ax.hlines((row - .17, row + .17), -10, 20, color=color, alpha=.50)
                for x, value in zip((-5, 5, 15), levels):
                    ax.text(x, row, f"{value:02X}", ha="center", va="center", fontsize=9)
                ax.vlines((0, 10), row - .17, row + .17, color=color, alpha=.50)
            else:
                y = [row + (.19 if level else -.19) for level in levels]
                ax.step((-10, 0, 10, 20), (*y, y[-1]), where="post", color=color)
                ax.text(5, row, str(levels[1]), ha="center", va="center", fontsize=8)
        ax.set(title=f"Mode {mode} · sample at {center // 1000 + 5:,} ns",
               xlim=(-10, 20), ylim=(-.5, len(SIGNALS) - .5),
               xlabel=f"Time relative to {center // 1000:,} ns (ns)",
               xticks=(-10, 0, 5, 10, 20), yticks=range(len(SIGNALS)), yticklabels=LABELS[::-1])
        ax.tick_params(axis="y", length=0)
        fig.savefig(PLOTS / f"tb_simd_mode{mode}.png", dpi=180)
        plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vcd", nargs="?", type=Path, default=PLOTS.parent / "verilog/sim/simd.vcd")
    plot(parser.parse_args().vcd)
