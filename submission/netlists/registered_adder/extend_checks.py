"""Add seeded random timing, setup/hold and live-Cin bounds to the CLA4 results."""
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from random import Random

from sim import DATA, OUTPUTS, crossings, window, write_csv
from test_registered import BINARY, SEARCH, check, power, run

SEED = 20261202
RNG = Random(SEED)
RANDOM = [[(RNG.randrange(16), RNG.randrange(16), RNG.randrange(2))
           for _ in range(40)] for _ in range(4)]
CARRY_CASES = [(a, b, cin) for a, b in
               ((15, 0), (0, 15), (7, 0), (0, 7), (3, 8), (8, 3), (9, 6), (9, 14))
               for cin in (0, 0, 1, 1, 0, 0)]


def load_results(version):
    return json.loads((DATA / f"{version}_registered.json").read_text())


def margins(cases, data, edges, period, dff, groups):
    for index, case in enumerate(cases[1:], 1):
        capture = edges[index + 3]
        launch = capture - period
        traces = window(data, launch, capture + period - 25)
        t = traces[:, 0]
        for bit, output in enumerate(OUTPUTS):
            hits, rises = crossings(t, traces[:, bit + 11])
            # Setup measures the last D crossing before capture. Hold uses the
            # earliest D crossing afterwards. No crossing within a cycle is censored.
            for kind, mask in (("setup", (hits >= launch) & (hits <= capture)),
                               ("hold", (hits > capture) & (hits < capture + period - 25))):
                if not mask.any():
                    continue
                k = -1 if kind == "setup" else 0
                stamp, rising = hits[mask][k], rises[mask][k]
                edge = "rise" if rising else "fall"
                required = float(dff[f"{kind}_{edge}_pass_ps"])
                measured = capture - stamp if kind == "setup" else stamp - capture
                row = dict(group=groups, case=list(case), pin=output, edge=edge,
                           interval_ps=float(measured), requirement_ps=required,
                           margin_ps=float(measured - required))
                yield kind, row


def random_limit(version, previous, dff):
    name = DATA / f"{version}_random_clock.json"
    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        def at(period):
            def check_one(cases):
                data, edges = run(version, cases, period, 3)
                return check(cases, data, edges, period), list(margins(cases, data, edges, period, dff, "random"))
            results = list(pool.map(check_one, RANDOM))
            failures = [dict(batch=i, **err) for i, (items, _) in enumerate(results) for err in items]
            rows.append(dict(period_ps=period, failure_count=len(failures),
                             first_failure=json.dumps(failures[0]) if failures else "null"))
            print(version, "random", period, len(failures), flush=True)
            return failures, results

        low = previous["fail_ps"]
        high = previous["pass_ps"]
        failures, _ = at(previous["functional_period_ps"])
        assert not failures, failures
        failures, results = at(high)
        if failures:
            while failures:
                low = high
                first_failure = failures[0]
                high += 10
                failures, results = at(high)
                assert high <= previous["functional_period_ps"]
            if high - low > 5:
                trial, evidence = at(high - 5)
                if trial:
                    low, first_failure = high - 5, trial[0]
                else:
                    high, results = high - 5, evidence
        else:
            first_failure = previous["first_failure"]
    write_csv(DATA / f"{version}_random_clock.csv", rows)
    groups = [item for _, records in results for item in records]
    directed_cases = SEARCH
    if high != previous["pass_ps"]:
        # The full conservative run was verified previously. Recheck near the
        # new limit using the directed suite and all operands in four chunks.
        bundles = [BINARY[i:i + 128] for i in range(0, len(BINARY), 128)]
        joins = [BINARY[i-1:i+1] for i in (128, 256, 384)]
        directed_cases = SEARCH + [BINARY[-1], BINARY[0]] + [case for pair in joins for case in pair]
        with ThreadPoolExecutor(max_workers=5) as pool:
            checks = list(pool.map(lambda seq: check(seq, *run(version, seq, high, 2), high),
                                   [directed_cases, *bundles]))
        assert not any(checks), checks
    data, edges = run(version, directed_cases, high, 3)
    assert not check(directed_cases, data, edges, high)
    groups.extend(margins(directed_cases, data, edges, high, dff, "directed"))
    result = dict(version=version, seed=SEED, random_vectors=sum(map(len, RANDOM)),
                  pass_ps=high, fail_ps=low, fmax_GHz=1000 / high, first_failure=first_failure,
                  worst_margins={kind: min((m for k, m in groups if k == kind), key=lambda m: m["margin_ps"])
                                 for kind in ("setup", "hold")})
    name.write_text(json.dumps(result, indent=2) + "\n")
    return result


def cin_limit(version, period):
    def trial(offset):
        wave, edges = run(version, CARRY_CASES, period, 3, cin_offset=offset)
        failures = check(CARRY_CASES, wave, edges, period)
        return next(iter(failures), None)
    good, bad = 0, period - 25
    assert not trial(good) and trial(bad)
    while bad - good > 5:
        mid = (bad + good) // 2
        if trial(mid):
            bad = mid
        else:
            good = mid
    result = dict(period_ps=period, tested_operand_pairs=len(CARRY_CASES)//6,
                  pass_offset_ps=good, fail_offset_ps=bad, first_failure=trial(bad))
    print(version, "Cin", result, flush=True)
    return result


def timing_estimate(previous, dff, pin_loads):
    path = previous["worst_core_path"]
    matching = [r for r in pin_loads if r["load"].startswith(f'{previous["version"]}:{path["input"]}:')]
    cq = (100 if path["input"] == "cin" else
          max(float(r[f"cq_{edge}_ps"]) for r in matching for edge in ("rise", "fall")))
    setup = max(float(dff[f"setup_{edge}_pass_ps"]) for edge in ("rise", "fall"))
    hold = max(float(dff[f"hold_{edge}_pass_ps"]) for edge in ("rise", "fall"))
    delay = path["delay_ps"]
    return dict(DFF_cq_ps=cq, setup_ps=setup, signed_hold_ps=hold, core_delay_ps=delay,
                launch_plus_core_plus_setup_ps=cq + delay + setup,
                handout_delay_plus_setup_plus_hold_ps=delay + setup + hold)


def energy_metrics(measured, delay):
    p_mW = measured["core_uW"] / 1000
    t_ns = delay / 1000
    return dict(power_mW=p_mW, period_ps=measured["period_ps"],
                energy_per_addition_pJ=p_mW * measured["period_ps"] / 1000,
                pdp_pJ=p_mW * t_ns, edp_pJ_ns=p_mW * t_ns**2)


def operand_margins(version, period, pin_loads):
    loads = [row for row in pin_loads if row["load"].startswith(f"{version}:")]
    return {kind: {edge: period / 2 - max(float(row[f"{kind}_{edge}_pass_ps"]) for row in loads)
                   for edge in ("rise", "fall")} for kind in ("setup", "hold")}


def analyze(version, dff, pin_loads):
    previous = load_results(version)
    cached = DATA / f"{version}_random_clock.json"
    clock_result = json.loads(cached.read_text()) if cached.is_file() else random_limit(version, previous, dff)
    period = clock_result["pass_ps"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        current_cin = pool.submit(cin_limit, version, period)
        conservative_cin = pool.submit(cin_limit, version, previous["functional_period_ps"])
        near = previous["near_limit_power"]
        if period != near["period_ps"]:
            near = power(version, period)
            assert near["valid"], near
        estimate = timing_estimate(previous, dff, pin_loads)
        estimate["measured_minus_estimate_ps"] = period - estimate["launch_plus_core_plus_setup_ps"]
        return dict(clock_result, latest_Cin=[current_cin.result(), conservative_cin.result()],
                    operand_margins_ps=operand_margins(version, period, pin_loads),
                    analytical=estimate, maximum_rate=energy_metrics(near, estimate["core_delay_ps"]),
                    common_rate=energy_metrics(previous["common_power"], estimate["core_delay_ps"]))


def main():
    with (DATA / "dff_characterization.csv").open() as stream:
        dff, *pins = list(csv.DictReader(stream))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda v: analyze(v, dff, pins), ("v0", "v1")))
    (DATA / "cla4_extended_checks.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
