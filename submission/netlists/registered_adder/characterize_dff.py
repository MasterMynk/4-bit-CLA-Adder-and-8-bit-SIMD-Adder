"""Characterize the reference C2MOS cell under its inverter and CLA input loads."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json

import numpy as np
from matplotlib import pyplot as plt

from sim import (CORES, DATA, HERE, INPUTS, NETLISTS, OUTPUTS, PLOTS, VDD, RAIL,
                 charge, clock, crossings, heading, include, loads, sample,
                 settled, simulate, source, window, write_csv)

FIRST = 1000
PERIOD = 2000
TEST = FIRST + PERIOD
TITLE = heading(4, "C2MOS-DFF")
VECTORS = ("clk", "d", "q", "i(vcell)", "i(vclk)")
BASE = "\n".join([include(HERE / "dff.cir"), "Vcell vcell 0 1.8",
                  "Vload vload 0 1.8", "Xdff d clk q vcell 0 DFF_C2MOS"])


def make_load(version, pin=None, bias=0):
    if version == "inv":
        return "\n".join([include(NETLISTS / "gates" / "inv.cir"), loads(["q"])])
    path, name = CORES[version]
    bias_sources = [f"Vbias_{p} {p} 0 {bias * VDD:g}" for p in INPUTS if p != pin]
    pins = ["q" if p == pin else p for p in INPUTS]
    # Use the D pins of a clocked output bank as the CLA's actual load.
    output_bank = [f"Xbank_{p} {p} loadclk {p}_q vload 0 DFF_C2MOS" for p in OUTPUTS]
    return "\n".join([include(path), "Xcla " + " ".join((*OUTPUTS, *pins, "vload", "0", name)),
                      *bias_sources, "Eloadclk loadclk 0 clk 0 1",
                      *output_bank, loads([f"{p}_q" for p in OUTPUTS])])


def run(load, initial, data_changes, clk=None, stop=5000, step=2, save_deck=None):
    deck = "\n".join((BASE, load, clk or clock(FIRST, PERIOD),
                      source("d", "d", initial, data_changes)))
    return simulate(deck, VECTORS, stop, step, TITLE, save_deck=save_deck)


def capture(data, edge, old, expected, period=PERIOD):
    view = window(data, edge, edge + period - 25)
    edges, rises = crossings(view[:, 0], view[:, 3])
    mask = (edges >= edge) & (edges < edge + period - 25)
    if np.count_nonzero(mask) != (old != expected):
        return False
    if old != expected and rises[mask][0] != bool(expected):
        return False
    # The Q level must be settled before the falling edge and stay there.
    return settled(view[view[:, 0] >= edge + .4 * period, 3], expected)


def functional(load, inverted):
    rise = (1000, 3000, 5000, 7000, 31000, 33000)
    fall = (2000, 4000, 6000, 18000, 32000, 34000)
    clk = source("clk", "clk", 0, sorted([(t, 1) for t in rise] + [(t, 0) for t in fall]))
    changes = [(1500, 1), (2600, 0), (3500, 1), (5500, 0), (6500, 1),
               (8000, 0), (10000, 1), (13000, 0),
               (20000, 1), (24000, 0), (31500, 1)]
    data = run(load, inverted, [(t, b ^ inverted) for t, b in changes], clk,
               stop=35000, step=5)
    levels = [b ^ inverted for b in (0, 0, 1, 1, 0, 1)]
    for k, edge in enumerate(rise):
        end = rise[k + 1] if k + 1 < len(rise) else 35000
        stable = window(data, edge + 800, end - 50)
        assert settled(stable[:, 3], levels[k]), (edge, "retention")
        if k:
            q = window(data, edge - 25, edge + 800)
            hits, directions = crossings(q[:, 0], q[:, 3])
            assert len(hits) == (levels[k - 1] != levels[k]), (edge, hits)
            if len(hits):
                assert hits[0] >= edge and directions[0] == bool(levels[k])
    post_init = data[data[:, 0] >= 1800, 3]
    assert post_init.min() >= -RAIL and post_init.max() <= VDD + RAIL
    return data


def boundary(load, kind, polarity):
    # In the hold experiment the preceding clock primes Q to the opposite
    # state. D establishes the target, then the swept edge tries to remove it.
    old = 1 - polarity
    def experiment(offset, step):
        if kind == "setup":
            data = run(load, old, [(TEST + offset, polarity)], step=step)
        else:
            data = run(load, 1 - old, [(TEST - 650, old), (TEST + offset, 1 - old)], step=step)
        expected = polarity if kind == "setup" else old
        return capture(data, TEST, 1 - expected, expected), data

    good, bad = (-500, 500) if kind == "setup" else (500, -500)
    assert experiment(good, 5)[0] and not experiment(bad, 5)[0], (kind, polarity)
    while abs(good - bad) > 4:
        mid = (good + bad) // 2
        if experiment(mid, 5)[0]:
            good = mid
        else:
            bad = mid
    toward_bad = 1 if kind == "setup" else -1
    # Check both endpoints again on the fine grid before choosing the boundary.
    fine = {}

    def verify(offset):
        if offset not in fine:
            fine[offset] = experiment(offset, 1)
        return fine[offset]

    for _ in range(8):
        good_result, wave = verify(good)
        bad_result, _ = verify(bad)
        if good_result and not bad_result and abs(good - bad) == 1:
            break
        if not good_result:
            good -= 4 * toward_bad
        elif bad_result:
            bad += 4 * toward_bad
        else:
            mid = (good + bad) // 2
            if verify(mid)[0]:
                good = mid
            else:
                bad = mid
    else:
        raise ValueError(f"Unresolved {kind} boundary for D transition to {polarity}")
    return ((-good, -bad) if kind == "setup" else (good, bad)), wave


def cell_power(load):
    edges = [FIRST + i * PERIOD for i in range(9)]
    data = run(load, 0, [(t - 500, i % 2) for i, t in enumerate(edges) if i],
               stop=edges[-1] + 500, step=3)
    energy = VDD * charge(data[:, 0], -data[:, 4], edges[4] + 400, edges[8] + 400)
    return energy / (4 * PERIOD * 1e-12) * 1e6


def characterize(key, checkpoint=None):
    version, pin, bias = key
    load = make_load(version, pin, bias)
    tag = "inverter" if pin is None else f"{version}:{pin}:others={bias}"
    path = checkpoint / (tag.replace(":", "-").replace("=", "") + ".json") if checkpoint else None
    if path and path.is_file():
        return json.loads(path.read_text())
    retention = [functional(load, value) for value in (0, 1)]
    result = {"load": tag, "functional": "pass", "power_uW": cell_power(load)}
    waves = {}
    for value, direction in ((1, "rise"), (0, "fall")):
        stable = run(load, 1 - value, [(TEST - 600, value)], step=1,
                     save_deck=(DATA / "dff_inverter_example.cir" if pin is None and value else None))
        assert capture(stable, TEST, 1 - value, value)
        view = window(stable, TEST, TEST + 800)
        stamps = [crossings(view[:, 0], view[:, 3], level)[0][0]
                  for level in (.1 * VDD, .5 * VDD, .9 * VDD)]
        result[f"cq_{direction}_ps"] = stamps[1] - TEST
        result[f"q_{direction}_ps"] = abs(stamps[2] - stamps[0])
        result[f"q_{direction}_v"] = sample(stable, TEST + 800)[2]
        waves[f"cq_{direction}"] = view
        for kind in ("setup", "hold"):
            bounds, wave = boundary(load, kind, value)
            result[f"{kind}_{direction}_pass_ps"], result[f"{kind}_{direction}_fail_ps"] = bounds
            waves[f"{kind}_{direction}"] = window(wave, TEST - 350, TEST + 650)
        cap = run(load, value, [], step=1)
        t, clk_current = cap[:, 0], -cap[:, 5]
        baseline = np.interp(TEST - 50, t, clk_current)
        result[f"clk_cap_d{value}_fF"] = charge(t, clk_current - baseline, TEST - 25, TEST + 450) / VDD * 1e15
    if pin is None:
        save_plots(retention[0], waves, result)
    if path:
        pending = path.with_suffix(".tmp")
        pending.write_text(json.dumps(result) + "\n")
        pending.replace(path)
    return result


def save_plots(retention, waves, result):
    plt.style.use("dark_background")
    fig, axes = plt.subplots(3, 1, sharex=True, figsize=(10, 4), layout="constrained")
    fig.suptitle(TITLE + "\nCapture and retention with the prescribed inverter load")
    for i, (ax, label) in enumerate(zip(axes, ("CLK", "D", "Q")), 1):
        ax.plot(retention[:, 0] / 1000, retention[:, i], color="#58abd7")
        for edge in (1, 3, 5, 7, 31, 33):
            ax.axvline(edge, color=".65", linestyle=":", linewidth=.7)
        ax.set(ylabel=f"{label} (V)", yticks=[0, .9, 1.8])
    axes[-1].set_xlabel("Time (ns), dotted lines show rising edges")
    fig.savefig(PLOTS / "dff_retention.png", dpi=170)
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, sharex="col", figsize=(11, 5), layout="constrained")
    fig.suptitle(TITLE + "\nPrescribed inverter load, last passing setup and hold offsets")
    for row, direction in enumerate(("rise", "fall")):
        for ax, quantity in zip(axes[row], ("setup", "hold", "cq")):
            wave = waves[f"{quantity}_{direction}"]
            for i, (label, color) in enumerate(zip(("CLK", "D", "Q"), ("#d3d3d3", "#e67e22", "#58abd7")), 1):
                ax.plot(wave[:, 0] - TEST, wave[:, i], color=color, label=label)
            value = result[f"cq_{direction}_ps"] if quantity == "cq" else result[f"{quantity}_{direction}_pass_ps"]
            marker = -value if quantity == "setup" else value
            ax.axvline(0, linestyle=":", color=".7", linewidth=.8)
            ax.axvline(marker, linestyle=":", color="#eec67b", linewidth=.8)
            ax.axhline(.9, linestyle=":", color=".55", linewidth=.65)
            ax.set(title=f"{quantity.upper()} {direction}: {value:.2f} ps", yticks=[0, .9, 1.8])
            if row:
                ax.set_xlabel("Time from CLK crossing (ps)")
    axes[0, 0].legend(frameon=False, fontsize=8, loc="center right")
    fig.savefig(PLOTS / "dff_characterization.png", dpi=170)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--resume", action="store_true", help="Keep and reuse per-load checkpoints")
    args = parser.parse_args()
    DATA.mkdir(parents=True, exist_ok=True)
    checkpoint = DATA / ".dff_checkpoint" if args.resume else None
    if checkpoint:
        checkpoint.mkdir(exist_ok=True)
    keys = [("inv", None, 0), *((v, pin, bias) for v in CORES for pin in INPUTS[:-1] for bias in (0, 1))]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = []
        for row in pool.map(lambda key: characterize(key, checkpoint), keys):
            rows.append(row)
            print(row["load"], "PASS", f"clock-to-Q {row['cq_rise_ps']:.2f}/{row['cq_fall_ps']:.2f} ps", flush=True)
    write_csv(DATA / "dff_characterization.csv", rows)


if __name__ == "__main__":
    main()
