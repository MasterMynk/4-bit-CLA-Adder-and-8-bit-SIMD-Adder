"""Shared NGSPICE stimulus and waveform helpers. Times are in picoseconds."""
import csv
from os.path import relpath
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np

HERE = Path(__file__).resolve().parent
NETLISTS = HERE.parent
SUBMISSION = NETLISTS.parent
DATA = SUBMISSION / "ngspice_data" / "registered_adder"
PLOTS = SUBMISSION / "plots"
VDD = 1.8
EDGE = 50
RAIL = .1 * VDD
INPUTS = tuple(f"{letter}{bit}" for letter in "ab" for bit in range(4)) + ("cin",)
OUTPUTS = ("s0", "s1", "s2", "s3", "cout")
CORES = {
    "v0": (NETLISTS / "static_cmos_adder" / "cla4.cir", "CLA4"),
    "v1": (NETLISTS / "optimized_adder" / "cla4.cir", "CLA4_OPT"),
}


def include(path):
    return f'.include "{path}"'


def word(value, width):
    return [(value >> i) & 1 for i in range(width)]


def logic(state):
    a, b, cin = state
    return [*word(a, 4), *word(b, 4), cin]


def source(name, node, initial, changes):
    points = [f"0 {initial * VDD:g}"]
    old = initial
    for center, value in changes:
        if old != value:
            points.append(f"{center - EDGE/2:g}p {old * VDD:g} {center + EDGE/2:g}p {value * VDD:g}")
        old = value
    wave = "\n    + ".join(points)
    return f"V{name} {node} 0 PWL({wave})"


def clock(first, period):
    return f"Vclk clk 0 PULSE(0 {VDD} {first - EDGE/2:g}p {EDGE}p {EDGE}p {period/2 - EDGE:g}p {period}p)"


def heading(question, label):
    return f"Mayank-Ajay-Shigaonker-2026122004-question-{question}-part-I-{label}"


def simulate(deck, vectors, stop, step, title, save_from=0, save_deck=None):
    names = [v if "(" in v else f"v({v})" for v in vectors]
    body = "\n".join([
        "Registered CLA4 schematic simulation", include(NETLISTS / "TSMC_180nm.txt"),
        ".temp 27", deck, ".control", "set num_threads=1",
        "save " + " ".join(names),
        f"tran {step:g}p {stop:.12g}p {save_from:.12g}p {step:g}p",
        f'set curplottitle = "{title}"', "set filetype=binary",
        "write result.raw " + " ".join(names), "quit", ".endc", ".end", "",
    ])
    if save_deck:
        portable = re.sub(r'(?m)^\.include "([^"]+)"',
                          lambda match: include(relpath(match[1], save_deck.parent)), body)
        save_deck.write_text(portable)
    with tempfile.TemporaryDirectory(prefix="cla4_reg_") as scratch:
        folder = Path(scratch)
        (folder / "test.cir").write_text(body)
        run = subprocess.run(["ngspice", "-b", "test.cir"], cwd=folder,
                             capture_output=True, text=True)
        raw = folder / "result.raw"
        if run.returncode or not raw.is_file() or re.search("simulation interrupted|timestep too small", run.stderr, re.I):
            raise RuntimeError(run.stdout + run.stderr)
        header, payload = raw.read_bytes().split(b"Binary:\n", 1)
        count = int(re.search(rb"No. Variables:\s+(\d+)", header)[1])
        data = np.frombuffer(payload, dtype=np.float64).reshape((-1, count))
        order = [entry.split()[1].decode().lower() for entry in header.split(b"Variables:\n", 1)[1].splitlines()]
        assert count == len(names) + 1 and order[0] == "time", order
        data = data[:, [0, *(order.index(name.lower()) for name in names)]]
        data[:, 0] *= 1e12
        # Ngspice can finish a long transient within one maximum step of tstop.
        if data[-1, 0] < stop - step:
            raise RuntimeError(f"Incomplete waveform: {data[-1, 0]:.3f} versus {stop:.3f} ps")
        return data


def window(data, start, stop):
    t = data[:, 0]
    return data[max(0, np.searchsorted(t, start) - 1):np.searchsorted(t, stop, side="right")]


def crossings(t, v, level=VDD / 2):
    above = v >= level
    i = np.flatnonzero(above[:-1] != above[1:])
    times = t[i] + (level - v[i]) * (t[i + 1] - t[i]) / (v[i + 1] - v[i])
    return times, above[i + 1]


def sample(data, when):
    return np.array([np.interp(when, data[:, 0], trace) for trace in data[:, 1:].T])


def settled(trace, expected):
    return np.all(np.abs(trace - VDD * np.asarray(expected)) <= RAIL + 1e-9)


def charge(t, current, start, stop):
    inside = (start < t) & (t < stop)
    times = np.r_[start, t[inside], stop]
    return np.trapezoid(np.r_[np.interp(start, t, current), current[inside],
                              np.interp(stop, t, current)], times) * 1e-12


def loads(nodes, supply="vload"):
    return "\n".join(f"Xload{i} yl{i} {q} {supply} 0 INV WNF=10 WPF=20"
                     for i, q in enumerate(nodes))


def write_csv(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
