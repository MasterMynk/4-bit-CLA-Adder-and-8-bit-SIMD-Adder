import csv
from typing import NamedTuple

import numpy as np
from matplotlib import pyplot as plt

from plot_title import spice_plot_title
from tb_cla4_static import (
    DATA_DIR, INPUTS, OUTPUTS, PLOT_DIR, STAGE_NS, THRESHOLD, VDD, bits,
    check_function, crossings, measure_timing, plot_delay, timing_cases, write_timing_results,
)


BASELINE = "tb_cla4_static"
OPTIMIZED = "tb_cla4_optimized"
RAIL_TOLERANCE = 0.1 * VDD
OVERLAP_THRESHOLD_UA = 1.0


class OutputBehavior(NamedTuple):
    design: str
    case: int
    output: str
    expected_change: bool
    extra_crossings: int
    longest_glitch_ps: float
    peak_deviation_v: float
    settling_ps: float


class Overlap(NamedTuple):
    case: int
    bit: int
    start_ns: float
    end_ns: float
    peak_ns: float
    peak_ua: float
    fixed_propagate: bool


def save_rows(filename, rows, fields):
    with (DATA_DIR / filename).open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(rows)


def case_slice(time, case):
    return slice(*np.searchsorted(time, [case.edge_ns, case.edge_ns + STAGE_NS]))


def output_behavior(design, time, outputs, delays):
    triggers = {row.case: row.trigger_ns for row in delays}
    observations = []
    for index, case in enumerate(timing_cases(), 1):
        window = case_slice(time, case)
        times = time[window]
        before, after = bits(sum(case.before), 5), bits(sum(case.after), 5)
        for pin, old, new, trace in zip(OUTPUTS, before, after, outputs):
            voltages = trace[window]
            edges, _ = crossings(times, voltages)
            changes = old != new
            extra = len(edges) - int(changes)
            if extra < 0 or extra % 2:
                raise ValueError(f"{design} case {index} {pin} has inconsistent output crossings")
            pulse_widths = edges[1:extra:2] - edges[:extra:2]
            error = np.abs(voltages - new * VDD)
            outside = np.flatnonzero(error > RAIL_TOLERANCE)
            settled_ns = case.edge_ns
            if outside.size:
                last = outside[-1]
                if last + 1 == len(times):
                    raise ValueError(f"{design} case {index} {pin} did not settle by the next vector")
                settled_ns = np.interp(RAIL_TOLERANCE, error[last:last + 2][::-1],
                                       times[last:last + 2][::-1])
            observations.append(OutputBehavior(
                design, index, pin, changes, extra, np.max(pulse_widths, initial=0) * 1000,
                float(np.max(error)) if not changes else "",
                max(0, (settled_ns - triggers[index]) * 1000),
            ))
    return observations


def inspect_overlap(time, inputs, outputs, diagnostics):
    propagate = diagnostics[:4]
    carry = [inputs[-1], *diagnostics[4:7]]
    events, waveforms = [], []
    for bit, (p, c, s) in enumerate(zip(propagate, carry, outputs)):
        # The timing deck appends Pbar, Cbar, and the four BSIM drain currents per bit.
        offset = 7 + 6 * bit
        pb, cb, mn0, mp0, mn1, mp1 = diagnostics[offset:offset + 6]
        i0 = 1e6 * (np.abs(mn0) + np.abs(mp0))
        i1 = 1e6 * (np.abs(mn1) + np.abs(mp1))
        strength = np.minimum(i0, i1)
        skew = (c >= THRESHOLD) == (cb >= THRESHOLD)
        opposing_data = (np.abs(p - pb) >= THRESHOLD) & ((p - s) * (pb - s) < 0)
        overlaps = skew & opposing_data & (strength > OVERLAP_THRESHOLD_UA)
        waveforms.append((c, cb, p, pb, s, i0, i1))

        for index, case in enumerate(timing_cases(), 1):
            window = case_slice(time, case)
            samples = np.flatnonzero(overlaps[window]) + window.start
            if not samples.size:
                continue
            old_a, old_b, _ = case.before
            new_a, new_b, _ = case.after
            fixed_p = ((old_a ^ old_b) & (1 << bit)) == ((new_a ^ new_b) & (1 << bit))
            for run in np.split(samples, np.flatnonzero(np.diff(samples) > 1) + 1):
                peak = run[np.argmax(strength[run])]
                events.append(Overlap(index, bit, time[run[0]], time[run[-1]],
                                      time[peak], strength[peak], fixed_p))
    return events, waveforms


def plot_overlap(time, waveforms, events):
    if events:
        event = max(events, key=lambda row: row.peak_ua)
        center, bit = event.peak_ns, event.bit
        note = f"Case {event.case}, S{bit} — branch overlap ({event.peak_ua:.2f} µA)"
    else:
        # Compare each carry crossing with the nearest complement crossing of opposite polarity.
        candidates = []
        for bit, (c, cb, *_) in enumerate(waveforms):
            tc, rise_c = crossings(time, c)
            tb, rise_b = crossings(time, cb)
            for case in timing_cases():
                for stamp, rises in zip(tc, rise_c):
                    if not case.edge_ns <= stamp < case.edge_ns + STAGE_NS:
                        continue
                    opposite = tb[(rise_b != rises) & (tb >= case.edge_ns) & (tb < case.edge_ns + STAGE_NS)]
                    if opposite.size:
                        near = opposite[np.argmin(np.abs(opposite - stamp))]
                        candidates.append((abs(near - stamp), (near + stamp) / 2, bit))
        skew, center, bit = max(candidates)
        note = f"S{bit} — largest carry-complement skew ({skew * 1000:.1f} ps)"

    relative = time - center
    window = (relative >= -0.22) & (relative <= 0.42)
    c, cb, p, pb, s, i0, i1 = waveforms[bit]
    figure, axes = plt.subplots(3, 1, sharex=True, figsize=(10, 6), layout="constrained")
    traces = (
        ((c, "C"), (cb, "C complement")),
        ((p, "P"), (pb, "P complement"), (s, "Sum")),
        ((i0, "P branch"), (i1, "P complement branch")),
    )
    for ax, group, label in zip(axes, traces, ("Select (V)", "Data (V)", "Current magnitude (µA)")):
        for (trace, name), color in zip(group, ("#e67e22", "#3498db", "#bdc3c7")):
            ax.plot(relative[window], trace[window], label=name, color=color, linewidth=1.6)
        if events:
            ax.axvspan(event.start_ns - center, event.end_ns - center, color="#f4d35e", alpha=0.22)
        ax.set_ylabel(label)
        ax.legend(loc="upper right", ncols=len(group))
    axes[-1].set_xlabel("Time from highlighted event (ns)")
    heading = spice_plot_title("testbenches/tb_cla4_optimized_delay.cir")
    figure.suptitle(f"{heading}\nTG-only CLA4 — {note}")
    figure.savefig(PLOT_DIR / "tb_cla4_optimized_overlap.png")
    plt.close(figure)


def compare():
    observations = []
    for design, stem in (("baseline", BASELINE), ("transmission_gate", OPTIMIZED)):
        check_function(stem)
        time, *signals = np.loadtxt(DATA_DIR / f"{stem}_delay.dat", skiprows=1, unpack=True)
        time *= 1e9
        pin_count = len(INPUTS) + len(OUTPUTS)
        inputs, outputs = signals[:len(INPUTS)], signals[len(INPUTS):pin_count]
        delays = measure_timing(time, inputs + outputs)
        write_timing_results(delays, stem)
        worst = max(delays, key=lambda row: row.delay_ps)
        plot_delay(time, inputs, outputs, worst, stem,
                   "Static CMOS CLA4" if stem == BASELINE else "Transmission-gate CLA4")
        behavior = output_behavior(design, time, outputs, delays)
        observations.extend(behavior)
        print(f"{design}: {len(timing_cases())} transitions; {len(delays)} delays; "
              f"worst {worst.delay_ps:.3f} ps ({worst.input} to {worst.output}); "
              f"max settling {max(row.settling_ps for row in behavior):.3f} ps; "
              f"extra crossings {sum(row.extra_crossings for row in behavior)}; "
              f"longest glitch {max(row.longest_glitch_ps for row in behavior):.3f} ps")
    overlaps, waveforms = inspect_overlap(time, inputs, outputs, signals[pin_count:])
    plot_overlap(time, waveforms, overlaps)
    save_rows("tb_cla4_tg_output_behavior.csv", observations, OutputBehavior._fields)
    save_rows("tb_cla4_tg_overlap.csv", overlaps, Overlap._fields)
    if overlaps:
        peak = max(overlaps, key=lambda row: row.peak_ua)
        print(f"Detected {len(overlaps)} overlap intervals. Strongest: {peak.peak_ua:.2f} µA "
              f"in case {peak.case}, S{peak.bit}.")
    else:
        print(f"No branch overlap above {OVERLAP_THRESHOLD_UA:g} µA per branch.")
