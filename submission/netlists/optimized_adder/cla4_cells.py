"""Emit the CLA candidates using integer-lambda transistor dimensions."""
from dataclasses import dataclass
from pathlib import Path
import re

V0 = ("expanded", "conventional", "static")
TG = ("expanded", "conventional", "tg")
PG_OPTIONS = ("conventional", "aoi22", "nor_aoi21", "shared", "or_carry")
PINS = "s0 s1 s2 s3 cout a0 a1 a2 a3 b0 b1 b2 b3 cin vdd gnd"


@dataclass(frozen=True)
class Mos:
    name: str
    kind: str
    drain: str
    gate: str
    source: str
    width: int


class Block:
    def __init__(self, name, pins):
        self.name = name
        self.pins = pins
        self.lines = []
        self.devices = []
        self.reorders = {}

    def mos(self, kind, name, drain, gate, source, width):
        self.devices.append(Mos(f"m{kind}{name}", kind, drain, gate, source, width))

    def stack(self, kind, label, out, gates, rail, width):
        nodes = [out, *(f"{label}_{i}" for i in range(1, len(gates))), rail]
        for i, gate in enumerate(gates):
            size = width[gate] if isinstance(width, dict) else width
            self.mos(kind, f"{label}_{i}", nodes[i], gate, nodes[i + 1], size)

    def network(self, label, out, groups, widths=None):
        """Implement the complement of a sum of products with a dual CMOS network."""
        widths = widths or {}
        if any(len(term) > 1 for term in groups):
            # Series devices in one product can exchange gate assignments.
            for i, term in enumerate(groups):
                if len(term) > 1:
                    self.reorders[f"{label}:n{i}"] = term
        if len(groups) > 1:
            self.reorders[f"{label}:p"] = tuple(range(len(groups)))
        nterms = groups
        pnodes = [out, *(f"{label}_p{i}" for i in range(1, len(groups))), "vdd"]
        for i, gates in enumerate(nterms):
            self.stack("n", f"{label}n{i}", out, gates, "gnd",
                       widths.get("n", 4 * len(gates)))
            for j, gate in enumerate(gates):
                size = widths.get("p", 10 * len(groups))
                self.mos("p", f"{label}p{i}_{j}", pnodes[i], gate, pnodes[i + 1],
                         size[gate] if isinstance(size, dict) else size)

    def nand_of_sums(self, label, out, groups, widths=None):
        widths = widths or {}
        self.reorders[f"{label}:n"] = tuple(range(len(groups)))
        nnodes = [out, *(f"{label}_n{i}" for i in range(1, len(groups))), "gnd"]
        for i, gates in enumerate(groups):
            for j, gate in enumerate(gates):
                size = widths.get("n", 4 * len(groups))
                self.mos("n", f"{label}n{i}_{j}", nnodes[i], gate, nnodes[i + 1],
                         size[gate] if isinstance(size, dict) else size)
            self.stack("p", f"{label}p{i}", out, gates, "vdd",
                       widths.get("p", 10 * len(gates)))
            if len(gates) > 1:
                self.reorders[f"{label}:p{i}"] = gates

    def inv(self, label, out, gate, w=(4, 10)):
        self.network(label, out, ((gate,),), dict(zip(("n", "p"), w)))

    def nand(self, label, out, *gates, widths=None):
        self.network(label, out, (gates,), widths)

    def nor(self, label, out, *gates):
        self.network(label, out, tuple((g,) for g in gates))

    def xor(self, label, out, a, b, asymmetric=False):
        ab, bb = f"{label}_abar", f"{label}_bbar"
        inverter = (12, 14) if asymmetric else (4, 10)
        self.inv(f"{label}ia", ab, a, inverter)
        self.inv(f"{label}ib", bb, b, inverter)
        widths = {"n": {a: 12, b: 12, ab: 16, bb: 16},
                  "p": {a: 38, b: 38, ab: 34, bb: 34}} if asymmetric else {}
        # Explicit PMOS transistor order matches gates/xor2.cir.
        self.stack("p", f"{label}p0", out, (a, bb), "vdd", widths.get("p", 20))
        self.stack("p", f"{label}p1", out, (ab, b), "vdd", widths.get("p", 20))
        self.stack("n", f"{label}n0", out, (a, b), "gnd", widths.get("n", 8))
        self.stack("n", f"{label}n1", out, (ab, bb), "gnd", widths.get("n", 8))
        for kind, terms in (("p", ((a, bb), (ab, b))), ("n", ((a, b), (ab, bb)))):
            for i, term in enumerate(terms):
                self.reorders[f"{label}:{kind}{i}"] = term

    def render(self, edits):
        devices = {m.name: [m.kind, m.drain, m.gate, m.source, m.width]
                   for m in self.devices}
        for operation in edits.get("order", ()):
            block, selector = operation.split("/", 1)
            if block != self.name:
                continue
            label, group = selector.split(":")
            kind = group[0]
            if len(group) > 1:
                names = [name for name in devices if name.startswith(f"m{kind}{label}{group[1:]}_")]
                gates_and_widths = [(devices[name][2], devices[name][4]) for name in names]
                for name, (gate, width) in zip(names, reversed(gates_and_widths)):
                    devices[name][2], devices[name][4] = gate, width
            else:
                names = [name for name in devices if re.fullmatch(rf"m{kind}{label}\d+_\d+", name)]
                nodes = list(dict.fromkeys([devices[name][1] for name in names]
                                           + [devices[name][3] for name in names]))
                swap = dict(zip(nodes[1:-1], reversed(nodes[1:-1])))
                # Reverse the series groups, preserving the output and supply terminals.
                for name in names:
                    device = devices[name]
                    device[1], device[3] = swap.get(device[3], device[3]), swap.get(device[1], device[1])
                for name in names:
                    device = devices[name]
                    for i in (1, 3):
                        if device[i] == nodes[0]:
                            device[i] = nodes[-1]
                        elif device[i] == nodes[-1]:
                            device[i] = nodes[0]
        lines = [f".subckt {self.name} {self.pins}"]
        for name, (kind, drain, gate, source, width) in devices.items():
            width = edits.get("width", {}).get(f"{self.name}/{name}", width)
            bulk = "gnd" if kind == "n" else "vdd"
            lines.append(f"    {name} {drain} {gate} {source} {bulk} CMOS{kind.upper()}"
                         f" W={{{width}*90n}} L={{2*90n}}"
                         f" AS={{{width}*90n*5*90n}} AD={{{width}*90n*5*90n}}"
                         f" PS={{2*({width}+5)*90n}} PD={{2*({width}+5)*90n}}")
        lines.extend(self.lines)
        return "\n".join([*lines, f".ends {self.name}"])

    def instance(self, label, wires, block):
        self.lines.append(f"    X{label} {wires} {block}")


def pg_block(variant, historical):
    bitnames = "a b p gbar"
    pg = Block("PG_BIT_OPT", f"{bitnames} pc vdd gnd" if variant == "or_carry"
               else f"{bitnames} vdd gnd")
    historic = historical and variant == "aoi22"
    pg.nand("gen", "gbar", "a", "b", widths={"n": 6, "p": 10} if historic else None)
    if variant in ("conventional", "aoi22", "or_carry"):
        pg.xor("xor", "p", "a", "b", asymmetric=historic)
        if variant == "or_carry":
            pg.nor("nor", "pbar_c", "a", "b")
            pg.inv("orinv", "pc", "pbar_c")
    elif variant == "nor_aoi21":
        pg.nor("nor", "neither", "a", "b")
        pg.network("aoi", "p", (("a", "b"), ("neither",)))
    elif variant == "shared":
        pg.nand_of_sums("shared", "pbar", (("a", "b"), ("gbar",)))
        pg.inv("pinv", "p", "pbar")
    return pg


def carry_block(topology):
    carry = Block("CARRY_GEN_OPT", "c1 c2 c3 c4 p0 p1 p2 p3 gbar0 gbar1 gbar2 gbar3 cin"
                  " a0 a1 a2 b0 b1 b2 vdd gnd")
    if topology == "expanded":
        for bit in range(4):
            terms = [f"gbar{bit}"]
            for low in range(bit - 1, -1, -1):
                name = f"c{bit + 1}g{low}"
                carry.nand(name, name, *(f"p{i}" for i in range(bit, low, -1)),
                           f"a{low}", f"b{low}")
                terms.append(name)
            name = f"c{bit + 1}in"
            carry.nand(name, name, *(f"p{i}" for i in range(bit, -1, -1)), "cin")
            carry.nand(f"carry{bit + 1}", f"c{bit + 1}", *terms, name)
        return carry

    for bit in range(4):
        carry.inv(f"gi{bit}", f"g{bit}", f"gbar{bit}")
    carry.inv("p2i", "pbar2", "p2")
    carry.inv("cini", "cinbar", "cin")
    for high in (1, 3):
        lo = high - 1
        carry.nand(f"pg{high}", f"pbar{high}{lo}", f"p{high}", f"p{lo}")
        carry.network(f"gg{high}", f"gbar{high}{lo}", ((f"p{high}", f"g{lo}"), (f"g{high}",)))
    carry.inv("p10i", "p10", "pbar10")
    carry.nand("t1", "t1", "p0", "cin")
    carry.nand("carry1", "c1", "gbar0", "t1")
    carry.nand("t2", "t2", "p10", "cin")
    carry.nand("carry2", "c2", "gbar10", "t2")
    carry.nand_of_sums("carry3", "c3", (("cinbar", "pbar10", "pbar2"),
                                        ("gbar10", "pbar2"), ("gbar2",)))
    carry.nand_of_sums("carry4", "c4", (("cinbar", "pbar10", "pbar32"),
                                        ("gbar10", "pbar32"), ("gbar32",)))
    return carry


def make_blocks(architecture, historical=False):
    carry, pg, sum_style = architecture
    pg_bit = pg_block(pg, historical)
    pg_blocks = []
    frontend = Block("PG_GEN_OPT", "p0 p1 p2 p3 gbar0 gbar1 gbar2 gbar3"
                     + (" pc0 pc1 pc2 pc3" if pg == "or_carry" else "")
                     + " a0 a1 a2 a3 b0 b1 b2 b3 vdd gnd")
    summer = Block("SUM_GEN_OPT", "s0 s1 s2 s3 p0 p1 p2 p3 cin c1 c2 c3 vdd gnd")
    for bit, cin in enumerate(("cin", "c1", "c2", "c3")):
        suffix = f"_{bit}"
        stage = Block(pg_bit.name + suffix, pg_bit.pins)
        stage.devices, stage.reorders = pg_bit.devices.copy(), pg_bit.reorders.copy()
        pg_blocks.append(stage)
        pc = f" pc{bit}" if pg == "or_carry" else ""
        frontend.instance(f"pg{bit}", f"a{bit} b{bit} p{bit} gbar{bit}{pc} vdd gnd", stage.name)
        cell = Block(f"SUM_BIT_OPT{suffix}", "out p c vdd gnd")
        if sum_style == "static":
            cell.xor("xor", "out", "p", "c")
        else:
            cell.inv("ip", "pb", "p")
            cell.inv("ic", "cb", "c")
            for kind, control, branch, width in (
                ("n", "cb", "p", 4), ("p", "c", "p", 10),
                ("n", "c", "pb", 4), ("p", "cb", "pb", 10),
            ):
                cell.mos(kind, 0 if branch == "p" else 1, "out", control, branch, width)
        pg_blocks.append(cell)
        summer.instance(f"sum{bit}", f"s{bit} p{bit} {cin} vdd gnd", cell.name)
    top = Block("CLA4_OPT", PINS)
    pc = " pc0 pc1 pc2 pc3" if pg == "or_carry" else ""
    carry_props = pc or " p0 p1 p2 p3"
    top.instance("pg", f"p0 p1 p2 p3 gbar0 gbar1 gbar2 gbar3{pc} a0 a1 a2 a3 b0 b1 b2 b3 vdd gnd",
                 frontend.name)
    top.instance("carry", f"c1 c2 c3 cout{carry_props} gbar0 gbar1 gbar2 gbar3 cin a0 a1 a2 b0 b1 b2 vdd gnd",
                 "CARRY_GEN_OPT")
    top.instance("sum", "s0 s1 s2 s3 p0 p1 p2 p3 cin c1 c2 c3 vdd gnd", summer.name)
    return [*pg_blocks, frontend, carry_block(carry), summer, top]


def emit(architecture, edits=None, historical=False):
    edits = edits or {}
    blocks = make_blocks(architecture, historical)
    devices = {f"{b.name}/{m.name}": m.width for b in blocks for m in b.devices}
    order = [f"{b.name}/{entry}" for b in blocks for entry in b.reorders]
    size = sum(edits.get("width", {}).get(name, width) for name, width in devices.items())
    netlist = "* Generated by cla4_cells.py. Dimensions use 90 nm lambda.\n\n"
    netlist += "\n\n".join(block.render(edits) for block in blocks) + "\n"
    return netlist, dict(transistors=len(devices), width_lambda=size), devices, order
