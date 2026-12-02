"""Carry the NGSPICE plot heading into the exported figure."""
from pathlib import Path
import re

NETLISTS = Path(__file__).resolve().parents[1] / "netlists"


def spice_plot_title(deck):
    source = (NETLISTS / deck).read_text()
    return re.search(r'^\s*set curplottitle\s*=\s*"([^"]+)"', source, re.MULTILINE)[1]
