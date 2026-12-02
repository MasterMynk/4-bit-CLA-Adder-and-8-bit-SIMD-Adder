"""Run fair, reproducible NGSPICE comparisons of the complete CLA4."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np

from cla4_cells import PG_OPTIONS, TG, V0, emit

HERE = Path(__file__).resolve().parent
NETLISTS = HERE.parent
SUBMISSION = NETLISTS.parent
TB = NETLISTS / "testbenches"
DATA = SUBMISSION / "ngspice_data" / "cla4_optimization"
sys.path.insert(0, str(SUBMISSION / "plots"))
from tb_cla4_static import INPUTS, OUTPUTS, STAGE_NS, Transition, bits, check_levels, timing_cases

VDD = 1.8
EDGE_NS = .05
POWER_PERIOD_PS = 714.372
SEED = 2026122004
DUT = "Xdut " + " ".join((*OUTPUTS, *INPUTS)) + " {supply} 0 {name}"
MODEL = NETLISTS / "TSMC_180nm.txt"
LOADS = TB / "cla4_loads.inc"
NOT = NETLISTS / "gates" / "not.cir"


def include(path):
    return f'.include "{path}"'


def wrap_includes(path):
    return re.sub(r'^\.include "([^"]+)"',
                  lambda m: include((path.parent / m[1]).resolve()),
                  path.read_text(), flags=re.MULTILINE)


def pack(state):
    a, b, cin = state
    return (a << 5) | (b << 1) | cin


def unpack(word):
    return (word >> 5, (word >> 1) & 15, word & 1)


def final_cases(suite, start=0, stop=None):
    if suite == "single":
        # Euler circuit of the directed nine-dimensional hypercube.
        path, stack, next_bit = [], [0], [0] * 512
        while stack:
            word = stack[-1]
            bit = next_bit[word]
            if bit == 9:
                path.append(stack.pop())
            else:
                next_bit[word] += 1
                stack.append(word ^ (1 << bit))
        path.reverse()
        pairs = list(zip(path, path[1:]))
        assert len(set(pairs)) == 4608
    elif suite == "random":
        rng = random.Random(SEED)
        pairs = []
        seen = set()
        while len(pairs) < 512:
            a, b = rng.randrange(512), rng.randrange(512)
            if (a ^ b).bit_count() >= 2 and (a, b) not in seen:
                seen.add((a, b))
                pairs.append((a, b))
    else:
        pairs = [(480, 481), (481, 480), (30, 31), (31, 30)]

    edge = 1
    cases = []
    previous = None
    for old, new in pairs[start:stop]:
        if previous is not None and old != previous:
            edge += STAGE_NS
        cases.append(Transition(edge, unpack(old), unpack(new)))
        previous = new
        edge += STAGE_NS
    return cases


def stimulus(cases):
    def levels(state):
        a, b, cin = state
        return bits(a, 4) + bits(b, 4) + [cin]

    previous = levels(cases[0].before)
    lines = [[f"V{pin} {pin}_src 0 PWL(0 {value * VDD:g}"]
             for pin, value in zip(INPUTS, previous)]
    for case in cases:
        for time, state in ((case.edge_ns - STAGE_NS, case.before),
                            (case.edge_ns, case.after)):
            new = levels(state)
            for row, old, bit in zip(lines, previous, new):
                if old != bit:
                    row.append(f"+ {time}n {old * VDD:g} {time + EDGE_NS:g}n {bit * VDD:g}")
            previous = new
    for row in lines:
        if len(row) == 1:
            row.append(f"+ 1n {row[0].rsplit(' ', 1)[1]}")
    return "\n".join("\n".join(row) + ")" for row in lines)


def transient(cases, step_ps):
    drivers = [f"Xpre_{pin} {pin}_pre {pin}_src vdd 0 NOT WF=1\n"
               f"Xdrv_{pin} {pin} {pin}_pre vdd 0 NOT WF=4" for pin in INPUTS]
    stop = cases[-1].edge_ns + STAGE_NS
    return "\n".join(("Vdd vdd 0 1.8", *drivers, stimulus(cases),
                      f".tran {step_ps}p {stop}n 0 {step_ps}p"))


def run_spice(cell, circuit, vectors, name="CLA4_OPT", extra="", power=False):
    with tempfile.TemporaryDirectory(prefix="cla4_spice_") as dirname:
        folder = Path(dirname)
        (folder / "cell.cir").write_text(cell)
        (folder / "test.cir").write_text("\n".join([
            "CLA4 complete-circuit benchmark", include(MODEL),
            '.include "cell.cir"', include(NOT) if not extra else "", extra, circuit,
            DUT.format(supply="vdd_core" if power else "vdd", name=name),
            (LOADS.read_text().replace(" vdd 0", " vdd_load 0") if power else include(LOADS)),
            ".control", "set num_threads=1", "set filetype=binary",
            "save " + " ".join(vectors), "run",
            "write result.raw " + " ".join(vectors), "quit", ".endc", ".end",
        ]))
        done = subprocess.run(["ngspice", "-b", "test.cir"], cwd=folder,
                              capture_output=True, text=True, check=False)
        raw = folder / "result.raw"
        if done.returncode or not raw.is_file():
            raise RuntimeError(done.stdout + done.stderr)
        header, raw_data = raw.read_bytes().split(b"Binary:\n", 1)
        size = int(re.search(rb"No. Variables:\s+(\d+)", header)[1])
        return np.frombuffer(raw_data, dtype=np.float64).reshape(-1, size)


def cell_for(architecture, edits=None, historical=False, archived=False):
    architecture = tuple(architecture)
    generated, stats, *_ = emit(architecture, edits, historical)
    if archived and architecture in (V0, TG):
        path = (NETLISTS / "static_cmos_adder" / "cla4.cir" if architecture == V0
                else HERE / "cla4_tg_reference.cir")
        return wrap_includes(path), stats, "CLA4" if architecture == V0 else "CLA4_OPT", "* supplied inverter"
    return generated, stats, "CLA4_OPT", ""


def simulate(cell, circuit, signals, power=False):
    netlist, _, name, extra = cell
    vectors = [f"v({node})" if "(" not in node else node for node in signals]
    return run_spice(netlist, circuit, vectors, name, extra, power)


def check_dc(cell):
    result = simulate(cell, (TB / "cla4_dc_inputs.inc").read_text() + "\n.dc Vvector 0 511 1",
                      (*OUTPUTS, *(f"xdut.p{i}" for i in range(4)),
                       *(f"xdut.gbar{i}" for i in range(4)), *(f"xdut.c{i}" for i in range(1, 4))))
    np.testing.assert_array_equal(result[:, 0], np.arange(512))
    expected = []
    for word in range(512):
        a, b, cin = unpack(word)
        carries = [((a & ((1 << i) - 1)) + (b & ((1 << i) - 1)) + cin) >> i
                   for i in range(1, 4)]
        expected.append(bits(a + b + cin, 5) + bits(a ^ b, 4) + bits(~(a & b), 4) + carries)
    check_levels(result[:, 1:], expected, "CLA4 DC")
    return 512


def crossings(t, v):
    a = v >= VDD / 2
    i = np.flatnonzero(a[:-1] != a[1:])
    return t[i] + (VDD / 2 - v[i]) * (t[i + 1] - t[i]) / (v[i + 1] - v[i]), a[i + 1]


def measure(data, cases):
    time = data[:, 0] * 1e9
    left = np.searchsorted(time, [c.edge_ns for c in cases]) - 1
    right = np.searchsorted(time, [c.edge_ns + STAGE_NS for c in cases])
    rows = []
    for case_id, (case, lo, hi) in enumerate(zip(cases, left, right)):
        t, pins, outputs = time[lo:hi], data[lo:hi, 1:10], data[lo:hi, 10:15]
        changed = pack(case.before) ^ pack(case.after)
        pin_times = []
        for i, pin in enumerate(INPUTS):
            mask = 1 << (0 if i == 8 else i + 5 if i < 4 else i - 3)
            if changed & mask:
                edges, _ = crossings(t, pins[:, i])
                edge = edges[(edges >= case.edge_ns) & (edges < case.edge_ns + 1)]
                if not len(edge):
                    raise ValueError(f"{case}: no DUT input edge on {pin}")
                pin_times.append((edge[0], pin))
        pin_time, pin = min(pin_times)
        source_time = case.edge_ns + EDGE_NS / 2
        old, new = bits(sum(case.before), 5), bits(sum(case.after), 5)
        check_levels(np.array([outputs[0], outputs[-1]]), [old, new], f"transition {case}")
        for i, output in enumerate(OUTPUTS):
            v = outputs[:, i]
            edges, rise = crossings(t, v)
            toggle = old[i] != new[i]
            if toggle and (not len(rise) or rise[-1] != bool(new[i])):
                raise ValueError(f"{case}: no final 50% crossing on {output}")
            outside = np.flatnonzero(np.abs(v - new[i] * VDD) > .1 * VDD)
            settle = 0.
            if len(outside):
                last = outside[-1]
                rail = .9 * VDD if new[i] else .1 * VDD
                entering = t[last] + (rail - v[last]) * (t[last + 1] - t[last]) / (v[last + 1] - v[last])
                settle = max(0., (entering - source_time) * 1e3)
            excursion = (np.max(v) if not old[i] else VDD - np.min(v)) if not toggle else 0.
            rows.append(dict(case=case_id, before=pack(case.before), after=pack(case.after), input=pin,
                             output=output, direction=("rise" if new[i] else "fall") if toggle else "same",
                             delay_ps=(edges[-1] - source_time) * 1e3 if toggle else None,
                             pin_ps=(edges[-1] - pin_time) * 1e3 if toggle else None,
                             glitches=(len(edges) - int(toggle)) // 2,
                             settling_ps=settle, excursion_v=excursion))
    return rows


def timing(cell, cases, step):
    return measure(simulate(cell, transient(cases, step), (*INPUTS, *OUTPUTS)), cases)


def power(cell, step):
    deck = (TB / "tb_cla4_static_power.cir").read_text().split(".control")[0]
    lines = [line for line in deck.splitlines() if not line.startswith((".include", "Xload", "Xdut", ".csparam"))]
    start = 512 * POWER_PERIOD_PS * 1e-12
    stop = 2 * start
    circuit = "\n".join(lines) + f"\n.tran {step}p {stop:.14g} {start - POWER_PERIOD_PS * 1e-12:.14g} {step}p\n"
    result = simulate(cell, circuit, (*OUTPUTS, "i(Vcore)"), power=True)
    time, current = result[:, 0], result[:, -1]
    inside = (time > start) & (time < stop)
    t = np.r_[start, time[inside], stop]
    i = np.interp(t, time, current)
    samples = start + (np.arange(512) + .99) * POWER_PERIOD_PS * 1e-12
    states = np.array([bits(sum(unpack(word)), 5) for word in range(512)])
    voltage = np.column_stack([np.interp(samples, time, result[:, col]) for col in range(1, 6)])
    over = np.count_nonzero(np.any(np.abs(voltage - VDD * states) > .1 * VDD, axis=1))
    return dict(power_mw=float(-VDD * np.trapezoid(i, t) / (stop - start) * 1e3),
                power_vectors_outside_rails=int(over))


def summarize(rows):
    changing = [row for row in rows if row["delay_ps"] is not None]
    worst = max(changing, key=lambda row: row["delay_ps"])
    return dict(worst=worst, delay_ps=worst["delay_ps"],
                pin_delay_ps=max(row["pin_ps"] for row in changing),
                settling_ps=max(row["settling_ps"] for row in rows),
                glitches=sum(row["glitches"] for row in rows),
                outputs_toggling=len(changing))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n")
    temp.replace(path)


def write_csv(path, rows):
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def fingerprint():
    paths = [Path(__file__), HERE / "cla4_cells.py", MODEL, LOADS, NOT,
             NETLISTS / "static_cmos_adder" / "cla4.cir", HERE / "cla4_tg_reference.cir",
             *(NETLISTS / "common").glob("*"), *(NETLISTS / "gates").glob("*.cir"),
             TB / "cla4_dc_inputs.inc", TB / "tb_cla4_static_power.cir",
             SUBMISSION / "plots" / "tb_cla4_static.py"]
    return sha256(b"".join(p.read_bytes() for p in sorted(set(paths)))).hexdigest()


def configuration(architecture, edits=None, seed=False, archived=False):
    return dict(architecture=architecture, edits=edits or {}, historical=seed, archived=archived)


def evaluate(label, config, signature, step=5, directory="architectures"):
    path = DATA / directory / f"{label}.json"
    if path.exists():
        previous = json.loads(path.read_text())
        if previous["fingerprint"] == signature and previous["configuration"] == json.loads(json.dumps(config)):
            return previous
    cell = cell_for(**config)
    dc_vectors = check_dc(cell)
    rows = timing(cell, timing_cases(), step)
    stats = dict(label=label, configuration=config, fingerprint=signature, dt_ps=step,
                 dc_vectors=dc_vectors, **cell[1], **summarize(rows), **power(cell, step))
    stats["pdp_fj"] = stats["power_mw"] * stats["delay_ps"]
    stats["edp_fj_ps"] = stats["pdp_fj"] * stats["delay_ps"]
    write_json(path, stats)
    write_csv(path.with_suffix(".csv"), rows)
    print(f'{label}: {stats["delay_ps"]:.2f} ps, {stats["power_mw"]:.4f} mW', flush=True)
    return stats


# Integer-lambda seed dimensions for matching gates in the grouped carry.
# Each row gives NMOS and PMOS widths for a gate.
GROUPED_SEED = {
    "gi0": (16, 28), "gi1": (16, 28), "gi2": (16, 28), "gi3": (16, 28),
    "t1": (5, 6), "carry1": (7, 9), "gg1": (13, 22), "pg1": (13, 8),
    "p10i": (6, 5), "t2": (7, 9), "carry2": (4, 5), "cini": (6, 57),
    "p2i": (13, 8), "carry3": (10, 20), "gg3": (4, 6), "pg3": (6, 4),
    "carry4": (5, 10),
}


def starting_edits(carry, pg, historical):
    if not historical:
        return {}
    _, _, devices, _ = emit((carry, pg, "tg"), historical=True)
    widths = {}
    for name in devices:
        block, mos = name.split("/")
        if carry == "grouped" and block == "CARRY_GEN_OPT":
            for gate, width in GROUPED_SEED.items():
                if re.fullmatch(rf"m[np]{gate}[np]\d+_\d+", mos):
                    widths[name] = width[mos[1] == "p"]
        if carry == "expanded" and block == "CARRY_GEN_OPT":
            # The corresponding C1 product and final NAND are identical functions.
            for gate, width in (("c1in", (5, 6)), ("carry1", (7, 9))):
                if re.fullmatch(rf"m[np]{gate}[np]\d+_\d+", mos):
                    widths[name] = width[mos[1] == "p"]
    return {"width": widths}


def proposals(carry, pg, historical, parent, trial):
    config = configuration((carry, pg, "tg"), starting_edits(carry, pg, historical), historical)
    if parent:
        config["edits"] = json.loads(json.dumps(parent["configuration"]["edits"]))
    edits = config["edits"]
    if trial == 0:
        return config
    rng = random.Random(f"{SEED}:{carry}:{pg}:{historical}:{trial}")
    _, _, devices, ordering = emit(config["architecture"], historical=historical)
    widths = edits.setdefault("width", {})
    if trial % 4 == 0:
        opts = [key for key in ordering if key.split("/")[-1].startswith(("carry", "c", "xor"))]
        selection = rng.choice(opts or ordering)
        order = edits.setdefault("order", [])
        if selection in order:
            order.remove(selection)
        else:
            order.append(selection)
    else:
        # Bias proposals toward devices on the slowest observed input/output bits.
        worst = parent["worst"]
        input_bit = 0 if worst["input"] == "cin" else int(worst["input"][-1])
        output_bit = 3 if worst["output"] == "cout" else int(worst["output"][-1])
        group = trial % 3
        prefixes = (f"PG_BIT_OPT_{input_bit}/", "CARRY_GEN_OPT/", f"SUM_BIT_OPT_{output_bit}/")
        pool = [key for key in devices if key.startswith(prefixes[group])]
        if group == 1:
            carry_bit = output_bit + (worst["output"] == "cout")
            relevant = [key for key in pool if re.search(rf"(?:carry|/m[np]c){carry_bit}", key)]
            pool = relevant or pool
        elif group == 2 and worst["output"] == "cout":
            pool = [key for key in devices if key.startswith("CARRY_GEN_OPT/") and "carry4" in key]
        delta = rng.choice((-12, -7, -4, 4, 7, 12))
        for key in rng.sample(pool, min(len(pool), 2 + trial % 5)):
            value = widths.get(key, devices[key])
            widths[key] = max(4, min(64, value + delta))
    return config


def search_chain(carry, pg, historical, signature):
    best, results = None, []
    folder = DATA / "sizing"
    for trial in range(20):
        label = f"{carry}_{'prior' if historical else 'logical'}_{trial:02}"
        path = folder / f"{label}.json"
        config = proposals(carry, pg, historical, best, trial)
        cached = json.loads(path.read_text()) if path.exists() else {}
        if (cached.get("fingerprint") == signature
                and cached["configuration"] == json.loads(json.dumps(config))):
            stats = cached
        else:
            cell = cell_for(**config)
            stats = dict(label=label, configuration=config, fingerprint=signature, dt_ps=15,
                         **cell[1], **summarize(timing(cell, timing_cases(), 15)))
            write_json(path, stats)
            print(f'{label}: {stats["delay_ps"]:.2f} ps', flush=True)
        results.append(stats)
        if best is None or stats["delay_ps"] < best["delay_ps"]:
            best = stats
    return results


def score(stats):
    return stats["delay_ps"], stats["power_mw"], stats["width_lambda"]


def architectures(jobs, signature):
    candidates = [("v0", configuration(V0, archived=True)),
                  ("tg_reference", configuration(TG, archived=True))]
    candidates.extend((f"{carry}_{pg}", configuration((carry, pg, "tg"), seed=pg == "aoi22"))
                      for carry in ("expanded", "grouped") for pg in PG_OPTIONS)
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        return list(executor.map(lambda item: evaluate(*item, signature), candidates))


def finalists(nominal, jobs, signature, all_sizing=False):
    pq = {carry: min((row for row in nominal if row["label"].startswith(carry)), key=score)
          for carry in ("expanded", "grouped")}
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        chains = [(carry, row["configuration"]["architecture"][1], seed, signature)
                  for carry, row in pq.items() for seed in (False, True)]
        sizing = [row for batch in executor.map(lambda args: search_chain(*args), chains) for row in batch]
    distinct = []
    seen = set()
    for row in sorted(sizing, key=lambda row: row["delay_ps"]):
        design = sha256(cell_for(**row["configuration"])[0].encode()).hexdigest()
        if row["configuration"]["edits"] and design not in seen:
            distinct.append(row)
            seen.add(design)
    selected = [(row["label"], row["configuration"]) for row in (distinct if all_sizing else distinct[:2])]
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        refined = list(executor.map(lambda item: evaluate(*item, signature, directory="finalists"), selected))
    candidates = [*pq.values(), *refined, next(row for row in nominal if row["label"] == "tg_reference")]
    fastest = min(row["delay_ps"] for row in candidates)
    return sorted(candidates, key=lambda row: (
        row["delay_ps"] > fastest + 1,
        (row["power_mw"], row["width_lambda"], row["delay_ps"])
        if row["delay_ps"] <= fastest + 1 else score(row),
    ))


def validate(label, config, signature, suite, start, stop):
    path = DATA / "validation" / f"{label}_{suite}_{start:04}.csv"
    metadata = path.with_suffix(".json")
    if metadata.exists() and path.exists():
        previous = json.loads(metadata.read_text())
        if previous["fingerprint"] == signature and previous["configuration"] == json.loads(json.dumps(config)):
            return previous
    cases = final_cases(suite, start, stop)
    rows = timing(cell_for(**config), cases, 5)
    for row in rows:
        row["case"] += start
    path.parent.mkdir(parents=True, exist_ok=True)
    stats = dict(label=label, suite=suite, count=len(cases), configuration=config,
                 fingerprint=signature, **summarize(rows))
    write_csv(path, rows)
    write_json(metadata, stats)
    return stats


def final_validation(designs, jobs, signature):
    tasks = [(row["label"], row["configuration"], signature, suite, start, min(start + 128, count))
             for suite, count in (("mandated", 4), ("random", 512), ("single", 4608))
             for start in range(0, count, 128) for row in designs]
    with ThreadPoolExecutor(max_workers=jobs) as executor:
        batches = list(executor.map(lambda args: validate(*args), tasks))
    summary = []
    for row in designs:
        for suite in ("mandated", "random", "single"):
            group = [item for item in batches if item["label"] == row["label"] and item["suite"] == suite]
            summary.append(dict(label=row["label"], suite=suite,
                                count=sum(item["count"] for item in group),
                                delay_ps=max(item["delay_ps"] for item in group),
                                pin_delay_ps=max(item["pin_delay_ps"] for item in group),
                                worst=max(group, key=lambda item: item["delay_ps"])["worst"],
                                settling_ps=max(item["settling_ps"] for item in group),
                                glitches=sum(item["glitches"] for item in group)))
    write_json(DATA / "validation.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("smoke", "architectures", "size", "validate", "all"))
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args()
    signature = fingerprint()
    if args.stage == "smoke":
        for config in (configuration(V0, archived=True), configuration(TG, archived=True),
                       configuration(("grouped", "or_carry", "tg"))):
            cell = cell_for(**config)
            print(config["architecture"], check_dc(cell), summarize(timing(cell, timing_cases()[:4], 5)))
        return
    if args.stage in ("architectures", "size", "all"):
        results = architectures(args.jobs, signature)
        write_json(DATA / "architectures.json", results)
    if args.stage in ("size", "all"):
        results = finalists(results, args.jobs, signature)
        write_json(DATA / "finalists.json", results)
    if args.stage in ("validate", "all"):
        architectures_cache = json.loads((DATA / "architectures.json").read_text())
        nominal = [row for row in architectures_cache if row["label"] in ("v0", "tg_reference")]
        candidates = json.loads((DATA / "finalists.json").read_text())
        winner = candidates[0]
        if winner["label"] not in {row["label"] for row in nominal}:
            nominal.append(winner)
        final_validation(nominal, args.jobs, signature)


if __name__ == "__main__":
    main()
