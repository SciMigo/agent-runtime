"""Optional macOS integration test. Run with the agent-runtime environment.

This downloads the verified pilot and installs a private Lean toolchain if needed.
No browser, access token, course repository or running HTTP service is required.
"""

from textwrap import dedent

from agent_runtime import lean


def main() -> None:
    prefix = lean.install()
    for module, stem in enumerate(lean.STEMS):
        source = (lean.ROOT / "Lean4/Solutions" / f"{stem}.lean").read_text()
        for index, task in enumerate(lean.exercises(module)):
            answer = dedent(source[len(task["prefix"]) :].split("\n\n")[0]).strip()
            result = lean.check(prefix, module, index, answer)
            if not result["passed"]:
                raise RuntimeError(f"{stem} {task['name']}: {result}")
            print(stem, task["name"], "verified")
    for module, index, answer, expected in [
        (3, 5, "rfl", "failed"),
        (4, 4, "rfl", "failed"),
        (4, 5, "constructor", "⊢"),
        (5, 2, "assumption", "failed"),
        (5, 4, "exact hstep x y hx hy", "type mismatch"),
        (6, 0, "constructor", "⊢"),
        (6, 5, "exact True.intro", "type mismatch"),
        (7, 1, "constructor", "⊢"),
        (7, 5, "exact True.intro", "type mismatch"),
        (8, 2, "constructor", "⊢"),
        (8, 5, "exact True.intro", "type mismatch"),
        (9, 4, "intro hF", "⊢"),
        (9, 5, "exact True.intro", "type mismatch"),
        (10, 0, "intro h", "⊢"),
        (10, 5, "exact True.intro", "type mismatch"),
        (11, 3, "change act (g * h) x = x", "⊢"),
        (11, 5, "exact True.intro", "type mismatch"),
        (12, 0, "unfold Conjugate", "⊢"),
        (12, 5, "exact True.intro", "type mismatch"),
        (13, 0, "", "⊢"),
        (13, 5, "exact True.intro", "type mismatch"),
        (14, 0, "", "⊢"),
        (14, 5, "exact True.intro", "type mismatch"),
        (15, 0, "", "⊢"),
        (15, 5, "exact True.intro", "type mismatch"),
        (0, 0, "", "⊢ twice 3 = 6"),
        (0, 0, "exact True.intro", "type mismatch"),
        (0, 0, "sorry", "placeholders"),
        (0, 0, "rfl\n#eval 1", "tactics only"),
        (1, 5, "cases x <;> cases y <;> cases z <;> rfl", "act_product"),
    ]:
        result = lean.check(prefix, module, index, answer)
        if result["passed"] or expected not in str(result["message"]):
            raise RuntimeError(f"Expected {expected!r}, got {result}")
    # Later ring helpers must remain outside the Module 13 import graph.
    for index, task in enumerate(lean.exercises(13)):
        shortcut = f"apply {task['name']}_shared"
        if index == 5:
            shortcut = "exact ring_mul_left_cancel_shared hR ha h"
        result = lean.check(prefix, 13, index, shortcut)
        if result["passed"] or "unknown identifier" not in str(result["message"]).lower():
            raise RuntimeError(f"Expected an unavailable helper, got {result}")
    print("All 96 reference proofs and 36 negative checks passed.")


if __name__ == "__main__":
    main()
