"""Benchmark the two carry-gate stage widths and verify the chosen cell."""
from concurrent.futures import ThreadPoolExecutor
import json

from bench import (DATA, HERE, TITLE, crossings, delays, include, loads, run,
                   settled, simulate, source, window, write_csv)

CANDIDATES = [(0.5, 1), (1, 1), (0.5, 2), (1, 2), (1, 3), (1.5, 2), (2, 3),
              (2, 4), (3, 3), (3, 4), (3, 5), (4, 6)]
CARRY_CASES = [(255, 0, 0, 0), (255, 0, 1, 0), (255, 0, 0, 0),
               (0, 255, 0, 0), (0, 255, 1, 0), (0, 255, 0, 0)]
PERIOD = 2500


def score(sizing):
    done = run(CARRY_CASES, True, PERIOD, sizing, registered=False, step=4)
    data, edges, col = done
    measured = []
    for i in (1, 2, 4, 5):
        edge = edges[i + 2]
        traces = window(data, edge - 25, edge + PERIOD - 25)
        times = traces[:, 0]
        sign = bool(CARRY_CASES[i][2])
        stamps = []
        for pin in ("cout0", "xdut.cin1"):
            hits, directions = crossings(times, traces[:, col[pin]])
            matching = hits[directions == sign]
            assert len(matching) == 1, (sizing, pin, i, matching)
            stamps.append(float(matching[0]))
        measured.append(stamps[1] - stamps[0])
    records = delays(CARRY_CASES, True, PERIOD, done, False)
    return dict(inv_factor=sizing[0], nor_factor=sizing[1],
                carry_rise_ps=max(measured[::2]), carry_fall_ps=max(measured[1::2]),
                max_carry_ps=max(measured),
                max_cin_s7_ps=max(r["delay_ps"] for r in records if r["output"] == "s7"))


def standalone(sizing):
    # Contains all four input combinations, both sensitized arcs and blocked edges.
    cases = [(0, 0), (1, 0), (0, 0), (1, 0), (1, 1), (1, 0),
             (1, 1), (0, 1), (1, 1), (0, 1), (0, 0), (0, 1)]
    times = [1000 + PERIOD * i for i in range(len(cases))]
    deck = [include(HERE / "simd8.cir"), "Vcore vcore 0 1.8", "Vload vload 0 1.8",
            f"Xcell cin1 cout0 mode vcore 0 CARRY_GATE F_INV={sizing[0]:g} F_NOR={sizing[1]:g}",
            loads(["cin1"])]
    for index, node in enumerate(("cout0", "mode")):
        deck.append(source(node, node, cases[0][index], zip(times, (c[index] for c in cases))))
    data = simulate("\n".join(deck), ("cout0", "mode", "cin1"), times[-1] + PERIOD, 2,
                    TITLE + "-carry-gate", save_deck=DATA / "carry_gate_example.cir")
    rows = []
    for i, values in enumerate(cases):
        want = values[0] & (1 - values[1])
        trace = window(data, times[i] - 25, times[i] + PERIOD - 25)
        assert settled(trace[trace[:, 0] > times[i]+PERIOD/2, 3], want)
        if not i:
            continue
        before = cases[i - 1]
        prev = before[0] & (1 - before[1])
        hits, edges = crossings(trace[:, 0], trace[:, 3])
        assert len(hits) == (want != prev) and (not len(hits) or edges[0] == bool(want))
        j = next(j for j in range(2) if values[j] != before[j])
        pin = ("cout0", "mode")[j]
        trigger = crossings(trace[:, 0], trace[:, j + 1])[0][0]
        rows.append(dict(cout0=values[0], mode=values[1], cin1=want, input=pin,
                         output_edge=("rise" if want else "fall") if len(hits) else "stable",
                         delay_ps=float(hits[0] - trigger) if len(hits) else None))
    write_csv(DATA / "carry_gate_arcs.csv", rows)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=7) as pool:
        records = list(pool.map(score, CANDIDATES))
    write_csv(DATA / "carry_gate_sizing.csv", records)
    best = min(records, key=lambda r: r["max_carry_ps"])
    selected = best["inv_factor"], best["nor_factor"]
    standalone(selected)
    (DATA / "carry_gate_selected.json").write_text(json.dumps(best, indent=2) + "\n")
    print("Selected gate", best, flush=True)


if __name__ == "__main__":
    main()
