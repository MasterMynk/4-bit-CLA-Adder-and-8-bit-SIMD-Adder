"""Shared stimuli and measurements for direct and reconfigurable SIMD8."""
from pathlib import Path
from random import Random
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "registered_adder"))
from sim import (NETLISTS, PLOTS, SUBMISSION, VDD, charge, clock, crossings, include,
                 loads, sample, settled, simulate, source, window, word, write_csv)

DATA = SUBMISSION / "ngspice_data" / "simd_adder"
TITLE = "Mayank-Ajay-Shigaonker-2026122004-part-II-SIMD8"
FIRST = 2000
INPUTS = tuple(f"{letter}{bit}" for letter in "ab" for bit in range(8)) + ("cin", "simd_mode")
OUTPUTS = tuple(f"s{bit}" for bit in range(8)) + ("cout0", "cout1")
RAW = tuple(f"d{bit}" for bit in range(8)) + ("dc0", "dc1")
REGISTERED_INPUTS = tuple("q" + pin for pin in INPUTS[:-2]) + ("cin", "qm")
CONFIGS = {"direct": (False, 0), "mode0": (True, 0), "mode1": (True, 1)}
# Identical ordered operands and Cin for both modes and the direct baseline.
POWER_PATTERN = [(0xFF, 0, 0), (0xFF, 0, 1), (0x00, 0xFF, 1),
                 (0x55, 0xAA, 0), (0xAA, 0x55, 1), (0x77, 0x88, 1),
                 (0x38, 0x12, 1), (0x81, 0x93, 0), (0xF0, 0xF0, 1), (0xF9, 0x0F, 1)]


def bits(case):
    a, b, cin, mode = case
    return [*word(a, 8), *word(b, 8), cin, mode]


def ripple(case, gated):
    a, b, cin, mode = case
    low = (a & 15) + (b & 15) + cin
    high = (a >> 4) + (b >> 4) + (low >> 4 if not (gated and mode) else 0)
    return [*word(low, 4), *word(high, 4), low >> 4, high >> 4]


def case_label(case):
    a, b, cin, mode = case
    return f"{a:02X}/{b:02X}/{cin}/{mode}"


def named(cases, mode):
    return [(*case, mode) for case in cases]


def directed(mode):
    pairs = [((255, 0, 0), (255, 0, 1)), ((0, 255, 0), (0, 255, 1))]
    # Sensitize carry propagation/generation at each operand pin, both ways.
    for bit in range(8):
        mask = 1 << bit
        higher = 255 ^ ((mask << 1) - 1)
        for other, carry in ((0, 1), (1, 0)):
            fixed = (mask - 1) * carry + mask * other
            pairs.extend([((higher, fixed, carry), (higher | mask, fixed, carry)),
                          ((fixed, higher, carry), (fixed, higher | mask, carry))])
    pairs.extend([((0x99, 0xCC, 1), (0x99, 0xEE, 1)),
                  ((0x99, 0xFF, 1), (0x99, 0xDD, 1)),
                  ((0, 0x77, 1), (0, 0xFF, 1))])
    # Reuse the middle state for each rising/falling pair.
    return named([state for old, new in pairs for state in (old, new, old)], mode)


def random_cases(mode, count=128):
    rng = Random(20261202)
    return named([(rng.randrange(256), rng.randrange(256), rng.randrange(2)) for _ in range(count)], mode)


def electrical_deck(gated, registered, sizing):
    variant = "SIMD" if gated else "DIRECT"
    top = f"CLA8_{'REG_' if registered else ''}{variant}"
    inputs = (*INPUTS, "clk") if registered else INPUTS
    circuit = "registered_simd8.cir" if registered else "simd8.cir"
    parameters = f" F_INV={sizing[0]:g} F_NOR={sizing[1]:g}" if gated else ""
    return [include(HERE / circuit), "Vcore vcore 0 1.8", "Vload vload 0 1.8",
            f"Xdut {' '.join((*OUTPUTS, *inputs, 'vcore', '0', top))}{parameters}",
            loads(OUTPUTS)]


def run(cases, gated, period, sizing, *, registered=True, step=5, power=False, save_deck=None):
    sequence = [cases[0], cases[0], *cases, cases[-1]]
    edges = FIRST + period * np.arange(len(sequence))
    values = np.array([bits(case) for case in sequence])
    deck = electrical_deck(gated, registered, sizing)
    if registered:
        deck.append(clock(FIRST, period))
    for i, pin in enumerate(INPUTS):
        offset = (100 if pin == "cin" else -period / 2) if registered else 0
        deck.append(source(pin, pin, values[0, i], zip(edges + offset, values[:, i])))
    path = "xdut.xcore" if registered else "xdut"
    carry_in = (f"{path}.cin1",) if gated else ()
    names = ("clk", "cin", *(f"xdut.{p}" for p in REGISTERED_INPUTS if p != "cin"),
             *(f"xdut.{p}" for p in RAW), *OUTPUTS, *carry_in) if registered else (
                 *INPUTS, *OUTPUTS, *carry_in)
    if power:
        names += ("i(vcore)", "i(vclk)", "i(vload)")
    data = simulate("\n".join(deck), names, edges[-1] + period - 20, step,
                    TITLE, save_deck=save_deck)
    return data, edges, {name: i for i, name in enumerate(names, 1)}


def first_failure(cases, gated, period, run_data):
    data, edges, col = run_data
    qcols = [col[pin] for pin in OUTPUTS]
    for i, state in enumerate(cases):
        capture = edges[i + 3]
        levels = ripple(state, gated)
        previous = ripple(cases[max(0, i - 1)], gated)
        traces = window(data, capture - 25, capture + period - 25)
        final_zone = traces[traces[:, 0] >= capture + .8 * period]
        for name, qcol, old, new in zip(OUTPUTS, qcols, previous, levels):
            hits, direction = crossings(traces[:, 0], traces[:, qcol])
            if (len(hits) != (new != old)
                    or len(hits) and (hits[0] < capture or direction[0] != bool(new))
                    or len(final_zone) == 0 or not settled(final_zone[:, qcol], new)):
                return dict(vector=i, before=case_label(cases[max(0, i - 1)]),
                            after=case_label(state), output=name, expected=new)
        # The two carries are visible at Q, and gated carry is checked before capture.
        if gated:
            incoming = data[:, col["xdut.xcore.cin1"]]
            if not settled(np.interp(capture - 25, data[:, 0], incoming), levels[8] & (1 - state[3])):
                return dict(vector=i, after=case_label(state), output="cin1", expected=levels[8] & (1 - state[3]))
    return None


def delays(cases, gated, period, run_data, registered):
    data, edges, col = run_data
    records = []
    pin_names = REGISTERED_INPUTS if registered else INPUTS
    inputs = [("cin" if p == "cin" else "xdut." + p) if registered else p for p in pin_names]
    outputs = [f"xdut.{p}" for p in RAW] if registered else OUTPUTS
    for i, (before, after) in enumerate(zip(cases, cases[1:]), 1):
        launch = edges[i + 2]
        trace = window(data, launch - 25, launch + period - 25)
        t = trace[:, 0]
        events = []
        for p, name, old, val in zip(inputs, INPUTS, bits(before), bits(after)):
            if old != val and (gated or name != "simd_mode"):
                hits, dirs = crossings(t, trace[:, col[p]])
                edge = hits[(hits > launch - 2) & (dirs == bool(val))]
                if len(edge):
                    events.append((float(edge[0]), name))
        expected = ripple(after, gated)
        if not settled(sample(data, launch + .85 * period)[[col[x] - 1 for x in outputs]], expected):
            raise ValueError(f"Wrong settling at {case_label(after)}")
        if not events:
            continue
        trigger, name = min(events)
        for out, p, old, new in zip(OUTPUTS, outputs, ripple(before, gated), expected):
            hits, dirs = crossings(t, trace[:, col[p]])
            if old != new:
                targets = hits[(hits >= trigger) & (dirs == bool(new))]
                if not len(targets):
                    raise ValueError(f"Missing transition {name} to {out} at {case_label(after)}")
                target = float(targets[-1])
                records.append(dict(index=i, before=case_label(before), after=case_label(after),
                                    input=name, output=out, edge="rise" if new else "fall",
                                    delay_ps=target - trigger, launch_to_D_ps=target - launch,
                                    trigger_ps=trigger, target_ps=target))
    return records


def measure_power(gated, mode, period, sizing):
    pattern = named(POWER_PATTERN, mode)
    cases = pattern * 2
    done = run(cases, gated, period, sizing, step=3, power=True)
    failure = first_failure(cases, gated, period, done)
    if failure:
        return {"failure": failure}
    data, edges, col = done
    t = data[:, 0]
    # Same clock phase at both endpoints, after the first repetition.
    start = float(edges[2 + len(pattern)] - period / 4)
    end = start + len(pattern) * period
    seconds = (end - start) * 1e-12
    energy = {name: charge(t, -data[:, col[current]] * voltage, start, end)
              for name, current, voltage in (
                  ("core", "i(vcore)", VDD), ("clock", "i(vclk)", data[:, col["clk"]]),
                  ("load", "i(vload)", VDD))}
    return dict(period_ps=period, cycles=len(pattern), start_ps=start, stop_ps=end,
                **{f"{name}_mW": 1e3 * joule / seconds for name, joule in energy.items()})
