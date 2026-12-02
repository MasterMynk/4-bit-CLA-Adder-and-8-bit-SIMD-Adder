"""Find the tested clock limit of the registered V0 and V1 schematics."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sys

import numpy as np
from matplotlib import pyplot as plt

from sim import (DATA, HERE, INPUTS, OUTPUTS, PLOTS, VDD, charge, clock,
                 crossings, heading, include, loads, logic, sample, settled,
                 simulate, source, window, word, write_csv)

sys.path.insert(0, str(PLOTS))
from tb_cla4_static import timing_cases

FIRST = 1000
CIN_OFFSET = 100
TITLE = heading(6, "registered-CLA4")
PINS = tuple(f"xdut.{p}_q" for p in INPUTS[:-1]) + ("cin",)
CORE_OUT = tuple(f"xdut.{p}_d" for p in OUTPUTS)
VECTORS = ("clk", *PINS, *CORE_OUT, *OUTPUTS, "i(vcore)", "i(vclk)", "i(vload)")
BINARY = [(n >> 5, (n >> 1) & 15, n & 1) for n in range(512)]
LIMITING = [((9, 12, 1), (9, 14, 1)), ((9, 15, 1), (9, 13, 1))]
DIRECTED = [state for case in timing_cases() for state in (case.before, case.after)]
DIRECTED += [state for pair in LIMITING for state in (*pair, *reversed(pair))]
# Each directed pair is adjacent, including transitions which sensitize hold.
SEARCH = [*DIRECTED, *((a, b, cin) for a, b, cin in BINARY if
                      (a, b) in ((0, 0), (15, 15), (15, 0), (0, 15)))]


def run(version, cases, period, step, power=False, save_deck=None, cin_offset=CIN_OFFSET):
    name = f"CLA4_REG_{version.upper()}"
    sequence = [cases[0], cases[0], *cases, cases[-1]]
    edge = FIRST + period * np.arange(len(sequence))
    values = np.array([logic(v) for v in sequence])
    sources = []
    for i, pin in enumerate(INPUTS):
        centers = edge + cin_offset if pin == "cin" else edge - period / 2
        sources.append(source(pin, pin, values[0, i], zip(centers, values[:, i])))
    deck = "\n".join([
        include(HERE / f"cla4_{version}.cir"), "Vcore vcore 0 1.8", "Vload vload 0 1.8",
        clock(FIRST, period), *sources,
        "Xdut " + " ".join((*OUTPUTS, *INPUTS, "clk", "vcore", "0", name)),
        loads(OUTPUTS),
    ])
    signals = VECTORS if power else VECTORS[:-3]
    data = simulate(deck, signals, edge[-1] + period - 20, step,
                    TITLE + "-" + version.upper(), save_deck=save_deck)
    return data, edge


def state_text(state):
    a, b, cin = state
    return f"({a:X},{b:X},{cin})"


def check(cases, data, edge, period):
    failures = []
    for i, state in enumerate(cases):
        index = i + 2
        capture = edge[index + 1]
        old = word(sum(cases[max(0, i - 1)]), 5)
        expected = word(sum(state), 5)
        before_capture = sample(data, capture - 25)
        for j, bit in enumerate(logic(state)[:-1]):
            if not settled(before_capture[1 + j], bit):
                failures.append(dict(vector=i, state=state_text(state),
                                     signal=INPUTS[j], issue="operand Q late"))
        traces = window(data, capture - 25, capture + period - 25)
        for j, (name, was, want) in enumerate(zip(OUTPUTS, old, expected)):
            q = traces[:, 16 + j]
            hits, rise = crossings(traces[:, 0], q)
            if (len(hits) != int(was != want)
                    or len(hits) and (hits[0] < capture or rise[0] != bool(want))
                    or not settled(q[traces[:, 0] >= capture + .8 * period], want)):
                failures.append(dict(vector=i, state=state_text(state),
                                     signal=name, issue="capture or retention"))
    return failures


def core_delay(cases, data, edge, period):
    records = []
    for i, (old, state) in enumerate(zip(cases, cases[1:]), 1):
        launch = edge[i + 2]
        traces = window(data, launch - 25, launch + period - 25)
        times = traces[:, 0]
        changed = []
        for j, (earlier, later) in enumerate(zip(logic(old), logic(state))):
            if earlier != later:
                hits, direction = crossings(times, traces[:, 2 + j])
                valid = hits[(hits >= launch) & (direction == bool(later))]
                if valid.size:
                    changed.append((valid[0], INPUTS[j]))
        if not changed:
            continue
        trigger, pin = min(changed)
        for j, (was, want) in enumerate(zip(word(sum(old), 5), word(sum(state), 5))):
            if was == want:
                continue
            hits, direction = crossings(times, traces[:, 11 + j])
            valid = hits[(hits >= trigger) & (direction == bool(want))]
            if valid.size:
                records.append(dict(vector=i, before=state_text(old), after=state_text(state),
                                    input=pin, output=OUTPUTS[j], trigger_ps=float(trigger),
                                    target_ps=float(valid[-1]), delay_ps=float(valid[-1] - trigger)))
    return max(records, key=lambda row: row["delay_ps"])


def test(version, cases, period, step):
    data, edge = run(version, cases, period, step)
    return check(cases, data, edge, period)


def sweep(version, conservative, output, bracket=None, resume=False):
    tested = {}
    bundles = [BINARY[i:i + 128] for i in range(0, len(BINARY), 128)]
    # Retain binary wrap and chunk-boundary transitions in separate directed pairs.
    joins = [state for i in (0, 128, 256, 384)
             for state in (BINARY[i - 1], BINARY[i])]
    directed = SEARCH + joins

    def check_if_needed(name, cases, period, step):
        if not resume:
            return next(iter(test(version, cases, period, step)), None)
        folder = output / ".period_checkpoint"
        folder.mkdir(exist_ok=True)
        path = folder / f"{version}-{name}-{period}ps-{step}ps.json"
        if path.is_file():
            return json.loads(path.read_text())
        failure = next(iter(test(version, cases, period, step)), None)
        pending = path.with_suffix(".tmp")
        pending.write_text(json.dumps(failure) + "\n")
        pending.replace(path)
        return failure

    def full(period, step):
        groups = dict(zip(("directed", "binary-0", "binary-128", "binary-256", "binary-384"),
                          [directed, *bundles]))
        with ThreadPoolExecutor(max_workers=5) as pool:
            failures = list(pool.map(lambda name: check_if_needed(name, groups[name], period, step), groups))
        for name, issue in zip(groups, failures):
            if issue:
                return dict(suite=name, **issue)
        return None

    def attempt(period, step=5, exhaustive=False):
        key = (period, step, exhaustive)
        if key not in tested:
            failure = full(period, step) if exhaustive else check_if_needed("directed", directed, period, step)
            tested[key] = failure
            print(version, period, "ps", "full" if exhaustive else "directed",
                  "pass" if failure is None else failure, flush=True)
        return tested[key]

    high = conservative
    while attempt(high, exhaustive=True):
        high *= 2
        if high > 16000:
            raise ValueError(f"{version} fails even at 16 ns")
    functional_period = high
    if bracket:
        low, high = bracket
    else:
        low = 200
        assert attempt(low), "Clock-limit scan did not reach a failing period"
        while high - low > 5:
            trial = ((high + low) // 10) * 5
            if attempt(trial):
                low = trial
            else:
                high = trial

    # Confirm on both workloads at 2 ps. Full-vector checks can reveal a
    # tighter limit than the directed screening, so re-bracket if needed.
    fine = 2
    if attempt(high, fine, True):
        low, high = high, functional_period
    elif not attempt(low, fine, True):
        low, high = (max(200, low - 25), low) if bracket else (200, low)
        if not attempt(low, fine, True):
            low = 200
    assert attempt(low, fine, True) and not attempt(high, fine, True)
    while high - low > 5:
        trial = ((high + low) // 10) * 5
        if attempt(trial, fine, True):
            low = trial
        else:
            high = trial

    result = dict(version=version, functional_vectors=512, functional_period_ps=functional_period,
                  pass_ps=high, fail_ps=low, fmax_GHz=1000 / high,
                  fine_step_ps=fine, first_failure=attempt(low, fine, True))
    if high > 205:
        result["guard_pass_ps"] = high + 25
        result["guard_failure"] = attempt(high + 25, fine, True)
    rows = [dict(version=version, period_ps=p, step_ps=s, exhaustive=e,
                 pass_status=f is None, first_failure=json.dumps(f))
            for (p, s, e), f in sorted(tested.items())]
    write_csv(output / f"{version}_period_sweep.csv", rows)
    return result


def timing_evidence(version, conservative):
    # Measure both the timing vectors and the exhaustive binary sequence.
    sets = [SEARCH, *[BINARY[i:i + 129] for i in range(0, len(BINARY), 128)]]
    def find(cases):
        data, edge = run(version, cases, conservative, 4)
        assert not check(cases, data, edge, conservative)
        return core_delay(cases, data, edge, conservative), cases
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(find, sets))
    metric, cases = max(results, key=lambda item: item[0]["delay_ps"])
    # Rerun the same history up to the critical vector plus pipeline flush.
    evidence = cases[:metric["vector"] + 1]
    data, edge = run(version, evidence, conservative, 4)
    launch = edge[metric["vector"] + 2]
    trace = window(data, launch - conservative * .35, launch + conservative * 1.45)
    return metric, (trace, launch)


def power(version, period):
    cases = BINARY * 2
    step = min(8, period / 100)
    data, edge = run(version, cases, period, step, power=True)
    failure = check(cases, data, edge, period)
    if failure:
        # Use the same resolution as the finer acceptance run if needed.
        data, edge = run(version, cases, period, 2, power=True)
        failure = check(cases, data, edge, period)
    if failure:
        return dict(period_ps=period, valid=False, first_failure=failure[0])
    start, stop = edge[512 + 2] - period / 4, edge[-1] - period / 4
    t = data[:, 0]
    col = data[:, -3:]
    secs = (stop - start) * 1e-12
    energy = [VDD * charge(t, -col[:, i], start, stop) for i in (0, 2)]
    clock_energy = charge(t, -col[:, 1] * data[:, 1], start, stop)
    return dict(period_ps=period, valid=True, window_ps=[start, stop], core_uW=1e6 * energy[0] / secs,
                clock_uW=1e6 * clock_energy / secs, load_uW=1e6 * energy[1] / secs)


def plot(trajectories, period):
    plt.style.use("dark_background")
    fig, axes = plt.subplots(3, 2, sharex="col", figsize=(11, 5.6), layout="constrained")
    fig.suptitle(TITLE + "\nLaunch, combinational propagation, and registered capture")
    for col, (version, (metric, (trace, launch))) in enumerate(trajectories.items()):
        t = (trace[:, 0] - launch) / 1000
        capture = period[version] / 1000
        bit = OUTPUTS.index(metric["output"])
        sets = [((1, "CLK"), (10, "Cin")),
                ((2 + INPUTS.index(metric["input"]), f"{metric['input'].upper()} at core"),
                 (11 + bit, f"{metric['output'].upper()} raw")),
                ((16 + bit, f"{metric['output'].upper()} registered"),)]
        for ax, curves in zip(axes[:, col], sets):
            for (index, label), color in zip(curves, ("#58abd7", "#e67e22")):
                ax.plot(t, trace[:, index], color=color, label=label)
            for stamp in (0, capture):
                ax.axvline(stamp, linestyle=":", color=".65", linewidth=.8)
            ax.set(ylabel="Voltage (V)", yticks=[0, .9, 1.8])
            ax.legend(loc="center right", frameon=False, fontsize=8)
        axes[1, col].axvspan((metric["trigger_ps"] - launch) / 1000,
                            (metric["target_ps"] - launch) / 1000,
                            color="#eec67b", alpha=.17)
        axes[0, col].set_title(f"{version.upper()}   {metric['before']} → {metric['after']}")
        axes[-1, col].set_xlabel("Time from launch crossing (ns)")
    fig.savefig(PLOTS / "cla4_registered_capture.png", dpi=170)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--period", type=int, default=2000, help="Conservative clock period in ps")
    parser.add_argument("--stage", choices=("limits", "power", "all"), default="all")
    parser.add_argument("--show", choices=("v0", "v1"))
    parser.add_argument("--resume", action="store_true", help="Keep and reuse per-workload clock checks")
    parser.add_argument("--bracket", type=int, nargs=2, metavar=("FAIL", "PASS"),
                        help="Recheck an observed clock bracket in ps for one variant")
    args = parser.parse_args()
    if args.bracket and (not args.show or not 200 <= args.bracket[0] < args.bracket[1] < args.period
                         or any(period % 5 for period in args.bracket)):
        parser.error("--bracket requires --show and increasing 5 ps-aligned periods")
    DATA.mkdir(parents=True, exist_ok=True)
    versions = (args.show,) if args.show else ("v0", "v1")
    paths = {v: DATA / f"{v}_registered.json" for v in versions}
    if args.stage != "power":
        with ThreadPoolExecutor(max_workers=2) as pool:
            def find_limit(version):
                result = sweep(version, args.period, DATA, args.bracket, args.resume)
                paths[version].write_text(json.dumps(result, indent=2) + "\n")
            list(pool.map(find_limit, versions))
    if args.stage != "limits":
        results = {v: json.loads(paths[v].read_text()) for v in versions}

        def near_limit(v, r):
            # A continuous two-pass power run provides an additional history
            # at the near-boundary period. Move up if that workload fails.
            from_period = r["pass_ps"]
            if r.get("near_limit_power", {}).get("valid"):
                print(v, "power", r["near_limit_power"], flush=True)
                return
            while not (near := power(v, r["pass_ps"]))["valid"]:
                r["fail_ps"] = r["pass_ps"]
                r["first_failure"] = near["first_failure"]
                r["pass_ps"] += 5
                if r["pass_ps"] > r["functional_period_ps"]:
                    raise ValueError(f"{v}: continuous power workload lost function")
                print(v, "power workload fails at", r["fail_ps"], "ps", flush=True)
            if r["pass_ps"] != from_period:
                assert not test(v, SEARCH, r["pass_ps"], 2)
            r["fmax_GHz"] = 1000 / r["pass_ps"]
            r["near_limit_power"] = near
            paths[v].write_text(json.dumps(r, indent=2) + "\n")
            print(v, "power", near, flush=True)

        with ThreadPoolExecutor(max_workers=4) as pool:
            evidence = {v: pool.submit(timing_evidence, v, r["functional_period_ps"])
                        for v, r in results.items()}
            list(pool.map(lambda v: near_limit(v, results[v]), versions))
            common = max(r["pass_ps"] for r in results.values())

            def finish(v):
                r = results[v]
                saved = r.get("common_power", {})
                if saved.get("period_ps") != common or not saved.get("valid"):
                    r["common_power"] = r["near_limit_power"] if common == r["pass_ps"] else power(v, common)
                assert r["common_power"]["valid"]
                trajectory = evidence[v].result()
                r["worst_core_path"] = trajectory[0]
                r["pdp_fJ"] = r["near_limit_power"]["core_uW"] * r["worst_core_path"]["delay_ps"] / 1000
                paths[v].write_text(json.dumps(r, indent=2) + "\n")
                print(v, "complete", r["worst_core_path"], flush=True)
                return trajectory

            trajectories = dict(zip(versions, pool.map(finish, versions)))
        if len(versions) == 2:
            plot(trajectories, {v: r["functional_period_ps"] for v, r in results.items()})
        run("v1", [(0, 0, 0), (15, 0, 1), (15, 0, 0), (9, 15, 1), (9, 13, 1)],
            args.period, 3, save_deck=DATA / "registered_v1_example.cir")


if __name__ == "__main__":
    main()
