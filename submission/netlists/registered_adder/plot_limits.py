"""Replay the first failing capture and its passing counterpart."""
from concurrent.futures import ThreadPoolExecutor
import json

from matplotlib import pyplot as plt

from sim import DATA, OUTPUTS, PLOTS, window, word
from test_registered import BINARY, SEARCH, TITLE, check, run

JOINS = [state for i in (0, 128, 256, 384) for state in (BINARY[i - 1], BINARY[i])]


def workload(suite):
    if suite == "directed":
        return SEARCH + JOINS
    if suite and suite.startswith("binary-"):
        start = int(suite.partition("-")[2])
        return BINARY[start:start + 128]
    return BINARY * 2


def replay(version, status, metrics):
    failure = metrics["first_failure"]
    vector, name = failure["vector"], failure["signal"]
    cases = workload(failure.get("suite"))[:vector + 2]
    period = metrics[f"{status}_ps"]
    data, edge = run(version, cases, period, metrics["fine_step_ps"])
    capture = edge[vector + 3]
    errors = check(cases, data, edge, period)
    bad = any(e["vector"] == vector and e["signal"] == name for e in errors)
    if (status == "pass" and bad) or (status == "fail" and not bad):
        raise ValueError(f"{version} {status} replay at {period} ps disagreed for {name}")
    view = window(data, capture - .55 * period, capture + .87 * period)
    index = OUTPUTS.index(name)
    return view, capture, index, word(sum(cases[vector]), 5)[index]


def main():
    plt.style.use("dark_background")
    fig, axes = plt.subplots(2, 2, figsize=(10, 5), sharex=True, layout="constrained")
    fig.suptitle(TITLE + "\nCapture at adjacent passing and failing periods")
    versions = ("v0", "v1")
    statuses = ("pass", "fail")
    metrics = {v: json.loads((DATA / f"{v}_registered.json").read_text()) for v in versions}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = {(v, s): pool.submit(replay, v, s, metrics[v]) for v in versions for s in statuses}
        for row, version in enumerate(versions):
            for ax, status in zip(axes[row], statuses):
                view, capture, index, expected = results[version, status].result()
                draw(ax, version, status, metrics[version], view, capture, index, expected, row)
    fig.savefig(PLOTS / "cla4_registered_limits.png", dpi=170)
    plt.close(fig)


def draw(ax, version, status, metrics, view, capture, index, expected, row):
    period = metrics[f"{status}_ps"]
    name = OUTPUTS[index]
    t = view[:, 0] - capture
    for trace, color, label in (
        (view[:, 1], "#bfc6ca", "CLK"),
        (view[:, 11 + index], "#e67e22", f"{name.upper()} at D"),
        (view[:, 16 + index], "#58abd7", f"{name.upper()} at Q"),
    ):
        ax.plot(t, trace, color=color, label=label)
    state = metrics["first_failure"]["state"]
    ax.axvline(0, color=".8", linestyle=":", linewidth=.7)
    ax.axhline(.9, color=".55", linestyle=":", linewidth=.6)
    ax.set(title=f"{version.upper()} {status} at {period} ps: {state}, expected Q={expected}",
           ylabel="Voltage (V)", yticks=[0, .9, 1.8])
    ax.legend(loc="upper right", frameon=False, fontsize=8)
    if row:
        ax.set_xlabel("Time from capture (ps)")


if __name__ == "__main__":
    main()
