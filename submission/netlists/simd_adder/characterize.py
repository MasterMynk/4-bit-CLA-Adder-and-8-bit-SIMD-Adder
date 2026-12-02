"""Verify the registered direct and SIMD adders and measure their schematic limits."""
from concurrent.futures import ThreadPoolExecutor
import json

from matplotlib import pyplot as plt

from bench import (CONFIGS, DATA, PLOTS, POWER_PATTERN, TITLE, delays,
                   directed, first_failure, measure_power, named, random_cases, run, window,
                   write_csv)

SAFE = 2500
STEP = 10
SWITCH = [(a, b, cin, mode) for a, b, cin in
          ((255, 0, 1), (0x88, 0x77, 1), (0x55, 0xAA, 0),
           (0x1F, 0x00, 1), (0xFF, 0x01, 0), (0xF0, 0x21, 1))
          for mode in (0, 1, 0)]


def load_sizing():
    selected = json.loads((DATA / "carry_gate_selected.json").read_text())
    return selected["inv_factor"], selected["nor_factor"]


def examples(mode):
    return named([(255, 0, 0), (255, 0, 1), (255, 0, 0), (0, 255, 0), (0, 255, 1)], mode)


def chunks(cases, size):
    # Boundary transactions are shared so the transition is checked in the following block.
    return [cases[max(0, i-1):i+size] for i in range(0, len(cases), size)]


def workloads(key, mode):
    cases = {f"directed-{i}": c for i, c in enumerate(chunks(directed(mode), 30))}
    cases.update({f"random-{i}": c for i, c in enumerate(chunks(random_cases(mode), 32))})
    cases["power-pattern"] = named(POWER_PATTERN, mode) * 2
    if key != "direct":
        cases["mode-transitions"] = SWITCH
    return cases


def cache_json(path, call):
    if path.is_file():
        return json.loads(path.read_text())
    data = call()
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data, indent=2) + "\n")
    pending.replace(path)
    return data


def measure_timing(key, gated, mode, sizing, suites, pool):
    def one(item):
        tag, cases, registered = item
        data = run(cases, gated, SAFE, sizing, registered=registered, step=5)
        if registered:
            issue = first_failure(cases, gated, SAFE, data)
            if issue:
                raise ValueError(f"{key} at {SAFE} ps {tag} {issue}")
        return [dict(group=tag, **row) for row in delays(cases, gated, SAFE, data, registered)]

    all_results = {}
    for reg in (False, True):
        label = "DFF-loaded" if reg else "inverter-loaded"
        path = DATA / f".{key}_{label}_timing.json"
        def calculate():
            jobs = [(tag, cases, reg) for tag, cases in suites.items()]
            return [row for rows in pool.map(one, jobs) for row in rows]
        rows = cache_json(path, calculate)
        write_csv(DATA / f"{key}_{label}_timing.csv", rows)
        all_results[label] = rows
    def metric(label):
        return max((r for r in all_results[label] if r["group"] != "mode-transitions"),
                   key=lambda row: row["delay_ps"])

    measured = {}
    for reg in (False, True):
        cases = examples(mode)
        saved = DATA / f"{key}_{'registered' if reg else 'combinational'}_example.cir"
        data = run(cases, gated, SAFE, sizing, registered=reg, step=2, save_deck=saved)
        records = delays(cases, gated, SAFE, data, reg)
        measured["DFF-loaded" if reg else "inverter-loaded"] = next(
            (row for row in records if row["index"] == 1 and row["output"] == "s7"), None)
    switching = [r for r in all_results["DFF-loaded"] if r["group"] == "mode-transitions"]
    print(key, "worst delays", metric("inverter-loaded")["delay_ps"],
          metric("DFF-loaded")["delay_ps"], "mandated", measured["inverter-loaded"], flush=True)
    return dict(inverter_loaded=metric("inverter-loaded"), dff_loaded=metric("DFF-loaded"),
                cin_to_s7=measured,
                mode_transition=max(switching, key=lambda row: row["delay_ps"], default=None)), all_results["DFF-loaded"]


def screen_cases(suites, records):
    chosen = []
    candidates = [r for r in records if r["group"] in suites]
    # Screen the slowest transitions first. The final search still replays
    # the complete workload, including transitions absent from this subset.
    for row in sorted(candidates, key=lambda r: r["launch_to_D_ps"], reverse=True):
        tag, i = row["group"], row["index"]
        span = (tag, max(0, i-2), min(len(suites[tag]), i+2))
        if not any(tag == prior and abs(i - start - 2) <= 2 for prior, start, _ in chosen):
            chosen.append(span)
        if len(chosen) == 4:
            break
    return [case for tag, start, end in chosen for case in ([suites[tag][start]] + suites[tag][start:end])]


def measure_limit(key, gated, sizing, suites, records, pool):
    saved = DATA / ".clock_checkpoint"
    saved.mkdir(exist_ok=True)
    rows = []
    hard = screen_cases(suites, records)

    def one(tag, cases, period, step):
        path = saved / f"{key}-{tag}-{period}ps-{step}ps.json"
        def execute():
            issue = first_failure(cases, gated, period, run(cases, gated, period, sizing, step=step))
            return {"failure": issue}
        return cache_json(path, execute)["failure"]

    def trial(period, complete=False, witness=None):
        step = 3 if complete or witness else 5
        groups = ({witness: suites[witness]} if witness else
                  suites if complete else {"fixed-screen": hard})
        results = list(pool.map(lambda item: one(*item, period, step), groups.items()))
        failure = next((dict(suite=tag, **r) for tag, r in zip(groups, results) if r), None)
        rows.append(dict(period_ps=period, complete=complete, step_ps=step,
                         first_failure=json.dumps(failure)))
        print(key, period, witness or ("full" if complete else "screen"), failure or "PASS", flush=True)
        return failure

    predicted = int(max(r["launch_to_D_ps"] for r in records if r["group"] in suites))
    predicted = (predicted + 80) // STEP * STEP
    low, high = max(400, predicted - 100), min(SAFE, predicted + 100)
    if not trial(low):
        low = 400
    if trial(high):
        high = SAFE
    while high - low > STEP:
        mid = (high + low) // (2 * STEP) * STEP
        if trial(mid):
            low = mid
        else:
            high = mid
    failure = trial(high, True)
    # The compact screening workload can miss a limiting history, so all
    # published pass/fail periods are confirmed on the full fixed workloads.
    if failure:
        while failure and high < SAFE:
            low = high
            witness = failure["suite"]
            high += STEP
            failure = trial(high, witness=witness) or trial(high, True)
    else:
        failure = trial(high - STEP, True)
        while not failure and high > 400 + STEP:
            high -= STEP
            failure = trial(high - STEP, True)
        low = high - STEP
    passing = [r for r in rows if r["complete"] and r["period_ps"] == high]
    assert passing and any(r["first_failure"] == "null" for r in passing), passing
    lower = next((r for r in rows if r["step_ps"] == 3 and r["period_ps"] == low
                  and r["first_failure"] != "null"), None)
    assert lower and lower["first_failure"] != "null", lower
    write_csv(DATA / f"{key}_registered_periods.csv", rows)
    return dict(pass_ps=high, fail_ps=low, fmax_MHz=1e6/high,
                first_failure=json.loads(lower["first_failure"]),
                checked_vectors={tag: len(cases) for tag, cases in suites.items()})


def add_metrics(power, timing):
    delay_ns = timing["inverter_loaded"]["delay_ps"] / 1000
    return dict(power, energy_per_addition_pJ=power["core_mW"] * power["period_ps"] / 1000,
                pdp_pJ=power["core_mW"] * delay_ns, edp_pJ_ns=power["core_mW"] * delay_ns**2)


def run_config(key, sizing, pool):
    gated, mode = CONFIGS[key]
    suites = workloads(key, mode)
    timing, records = measure_timing(key, gated, mode, sizing, suites, pool)
    fixed = {k: v for k, v in suites.items() if k != "mode-transitions"}
    limits = cache_json(DATA / f"{key}_registered_limit.json",
                        lambda: measure_limit(key, gated, sizing, fixed, records, pool))
    return dict(timing=timing, clock=limits)


def make_plot(sizing):
    plt.style.use("dark_background")
    fig, axes = plt.subplots(3, 1, sharex=True, figsize=(9, 5.6), layout="constrained")
    fig.suptitle(TITLE + "\nMandated Cin-to-S7 transition")
    for key, (gated, mode) in CONFIGS.items():
        cases = examples(mode)
        data, edges, col = run(cases, gated, SAFE, sizing, registered=False, step=2)
        trigger = edges[3]
        view = window(data, trigger - 200, trigger + 1800)
        ns = (view[:, 0] - trigger) / 1000
        for ax, pin in zip(axes, ("cin", "cout0", "s7")):
            ax.plot(ns, view[:, col[pin]], label=key)
        if gated:
            axes[1].plot(ns, view[:, col["xdut.cin1"]], linestyle=":", label=key + " cin1")
    for ax, pin in zip(axes, ("Cin", "Inter-block carry", "S7")):
        ax.set(ylabel=f"{pin} (V)")
        ax.axhline(.9, linestyle=":", color=".6", linewidth=.8)
        ax.axvline(0, linestyle=":", color=".6", linewidth=.8)
        ax.legend(loc="center right", frameon=False, fontsize=8)
    axes[-1].set_xlabel("Time from Cin crossing (ns)")
    fig.savefig(PLOTS / "simd8_schematic_cin_s7.png", dpi=170)
    plt.close(fig)


def main():
    sizing = load_sizing()
    with ThreadPoolExecutor(max_workers=12) as sims, ThreadPoolExecutor(max_workers=3) as configs:
        def configure(key):
            return run_config(key, sizing, sims)
        results = dict(zip(CONFIGS, configs.map(configure, CONFIGS)))
    common = max(r["clock"]["pass_ps"] for r in results.values())
    for key, (gated, mode) in CONFIGS.items():
        record = results[key]
        period = record["clock"]["pass_ps"]
        for which, pace in (("maximum_rate", period), ("common_rate", common)):
            power = cache_json(DATA / f".{key}_{pace}ps_power.json",
                               lambda: measure_power(gated, mode, pace, sizing))
            assert "failure" not in power, (key, pace, power)
            record[which] = add_metrics(power, record["timing"])
    for period in sorted({common, results["mode0"]["clock"]["pass_ps"], results["mode1"]["clock"]["pass_ps"]}):
        result = first_failure(SWITCH, True, period, run(SWITCH, True, period, sizing, step=3))
        results.setdefault("mode_switching", {})[period] = result
    direct, mode0 = results["direct"], results["mode0"]
    base = direct["timing"]["cin_to_s7"]["inverter-loaded"]["delay_ps"]
    delta = mode0["timing"]["cin_to_s7"]["inverter-loaded"]["delay_ps"] - base
    dff_base = direct["timing"]["cin_to_s7"]["DFF-loaded"]["delay_ps"]
    dff_delta = mode0["timing"]["cin_to_s7"]["DFF-loaded"]["delay_ps"] - dff_base
    power_delta = {kind: 100 * (mode0[kind]["core_mW"] / direct[kind]["core_mW"] - 1)
                   for kind in ("maximum_rate", "common_rate")}
    results["comparison"] = dict(delay_penalty_ps=delta, delay_penalty_pct=100*delta/base,
                                 dff_loaded_penalty_ps=dff_delta, dff_loaded_penalty_pct=100*dff_delta/dff_base,
                                 power_penalty_pct=power_delta)
    make_plot(sizing)
    (DATA / "simd8_characterization.json").write_text(json.dumps(results, indent=2) + "\n")
    print("SIMD8 complete", results["comparison"], flush=True)


if __name__ == "__main__":
    main()
