"""One cold service invocation, no persistent interpreter or compiler."""

import sys
from textwrap import dedent

from bench import check, lean

m, i = divmod(int(sys.argv[1]), 6)
task = lean.exercises(m)[i]
source = (lean.ROOT / "Lean4/Solutions" / f"{lean.STEMS[m]}.lean").read_text()
answer = dedent(source[len(task["prefix"]) :].split("\n\n")[0]).strip()
assert check(lean.install(), m, i, answer)["passed"]
