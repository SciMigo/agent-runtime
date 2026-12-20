"""Pinned SciMigo Lean worksheets. All editable text goes through sandboxed stdin."""

import hashlib
import json
import os
import platform
import re
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

DIGEST = "4559bdffaddad43ee9ccb68d503ceb764bb96e7f4630edf6246696c7be4caa39"
ROOT = Path.home() / ".agent-runtime" / "lean" / DIGEST[:16]
TOOLCHAIN = "leanprover/lean4:v4.16.0"
ELAN = {
    "arm64": ("aarch64", "168e74a381e01c4d6d322f04dc72ab08fec416cbfb3aaa7805f209231f61acf6"),
    "x86_64": ("x86_64", "bc2d0b6e303237480fe03080469f758748775a3f84d84c979e6ecce0517f425e"),
}
STEMS = (
    "M00_Essentials",
    "M01_Symmetry",
    "M02_Groups",
    "M03_Powers",
    "M04_Permutations",
    "M05_Subgroups",
    "M06_Cosets",
    "M07_Normality",
    "M08_Quotients",
    "M09_Homomorphisms",
    "M10_IsomorphismTheorems",
    "M11_GroupActions",
    "M12_SylowTheorems",
    "M13_Rings",
    "M14_Ideals",
    "M15_IntegralDomainsAndFields",
)


def download(url: str, path: Path, digest: str) -> None:
    subprocess.run(
        [
            "/usr/bin/curl",
            "-q",
            "-fsSL",
            "--proto",
            "=https",
            "--max-filesize",
            "32000000",
            "--retry",
            "2",
            "-o",
            str(path),
            url,
        ],
        check=True,
        timeout=120,
    )
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Download verification failed")


def install() -> Path:
    """Use the pinned toolchain if available. Otherwise bootstrap a private elan."""
    if platform.system() != "Darwin" or not Path("/usr/bin/sandbox-exec").exists():
        raise ValueError("Local browser proofs require macOS with sandbox-exec")
    ROOT.mkdir(exist_ok=True, parents=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        project = ROOT / "Lean4"
        if not project.exists():
            archive = work / "project.zip"
            download(
                "https://pub-ae0e951cb13d4628913ced2bc423d839.r2.dev/"
                f"abstract-algebra-lean4/lean4-{DIGEST[:16]}.zip",
                archive,
                DIGEST,
            )
            with zipfile.ZipFile(archive) as package:
                package.extractall(work)
            (work / "Lean4").rename(project)
        current = Path(os.environ.get("ELAN_HOME", Path.home() / ".elan"))
        tool = TOOLCHAIN.replace("/", "--").replace(":", "---")
        prefix = current / "toolchains" / tool
        if not (prefix / "bin/lean").is_file():
            home = ROOT / "elan"
            env = {**os.environ, "ELAN_HOME": str(home)}
            elan = home / "bin/elan"
            if not elan.exists():
                arch, digest = ELAN[platform.machine()]
                package_path = work / "elan.tar.gz"
                download(
                    "https://github.com/leanprover/elan/releases/download/"
                    f"v4.5.0/elan-{arch}-apple-darwin.tar.gz",
                    package_path,
                    digest,
                )
                with tarfile.open(package_path) as tar:
                    init = tar.extractfile("elan-init")
                    if not init:
                        raise ValueError("Missing elan installer")
                    installer = work / "elan-init"
                    installer.write_bytes(init.read())
                    installer.chmod(0o700)
                subprocess.run(
                    [installer, "-y", "--no-modify-path", "--default-toolchain", "none"],
                    env=env,
                    cwd=work,
                    check=True,
                    timeout=90,
                )
            subprocess.run(
                [elan, "toolchain", "install", TOOLCHAIN],
                cwd=work,
                env=env,
                check=True,
                timeout=900,
            )
            prefix = home / "toolchains" / tool
        prefix = prefix.resolve()
        subprocess.run(
            [
                prefix / "bin/lake",
                "build",
                "Powers",
                "Permutations",
                "Subgroups",
                "Cosets",
                "Normality",
                "Quotients",
                "Homomorphisms",
                "IsomorphismTheorems",
                "GroupActions",
                "Sylow",
                "Rings",
                "Ideals",
                "Domains",
            ],
            env={**os.environ, "PATH": f"{prefix}/bin:" + os.defpath},
            check=True,
            cwd=project,
            timeout=120,
        )
        return prefix


def exercises(module: int) -> list[dict[str, str]]:
    source = (ROOT / "Lean4/Solutions" / (STEMS[module] + ".lean")).read_text()
    matches = list(re.finditer(r"^theorem (\w+)\b.*?:= by", source, re.M | re.S))
    if len(matches) != 6:
        raise ValueError("Unexpected worksheet format")
    return [{"name": m[1], "statement": m[0], "prefix": source[: m.end()]} for m in matches]


def command(prefix: Path, lib: Path) -> list[str]:
    profile = """(version 1)(deny default)
    (allow process-exec (literal (param "BIN")))
    (allow file-read-metadata)(allow sysctl-read)
    (allow file-read* (literal "/") (subpath "/usr/lib") (subpath "/System")
      (literal "/dev/urandom") (literal "/dev/null")
      (subpath (param "LEAN")) (subpath (param "LIB")))"""
    lean = prefix / "bin/lean"
    return [
        "/usr/bin/sandbox-exec",
        "-D",
        f"BIN={lean}",
        "-D",
        f"LEAN={prefix}",
        "-D",
        f"LIB={lib}",
        "-p",
        profile,
        str(lean),
        "-j1",
        "-M512",
        "--json",
        "--stdin",
    ]


def check(prefix: Path, module: int, index: int, proof: str) -> dict[str, object]:
    task = exercises(module)[index]
    # Accept tactic bodies only. Even rejected Lean code never reaches an unsandboxed process.
    if not re.fullmatch(
        r"[\w\s'.,:;()\[\]{}=<>+*/|@!?\-←→↔⟨⟩·⊢∀∃≠⁻¹⊥∧∨¬∘▸]+", proof or " "
    ) or re.search(
        r"\b(import|open|namespace|end|macro|syntax|elab|run_tac|run_cmd|unsafe|axiom|"
        r"theorem|def|example|instance|set_option|attribute|initialize|opaque|where|"
        r"native_decide|sorry|admit)\b|/-|-/|--",
        proof,
    ):
        return {
            "passed": False,
            "message": "Enter tactics only. Remove comments, placeholders or declarations.",
        }
    header = task["prefix"]
    name = task["name"]
    body = "\n".join("  " + line for line in (proof.expandtabs(2).rstrip() or "skip").splitlines())
    code = f"{header}\n{body}\n#print axioms {name}\n"
    if name == "associative":
        code += f"#print {name}\n"
    lib = (ROOT / "Lean4/.lake/build/lib").resolve()
    with tempfile.TemporaryFile() as out:
        run = subprocess.run(
            command(prefix, lib),
            input=code.encode(),
            stdout=out,
            stderr=subprocess.DEVNULL,
            cwd="/",
            env={"LEAN_PATH": str(lib)},
            timeout=8,
        )
        out.seek(0)
        raw = out.read(128_001)
    if len(raw) > 128_000:
        return {"passed": False, "message": "Too much output. Try a smaller step."}
    messages = [json.loads(line) for line in raw.splitlines() if line.startswith(b"{")]
    errors = [m for m in messages if m["severity"] == "error"]
    if errors:
        first = errors[0]
        return {
            "passed": False,
            "line": max(1, first["pos"]["line"] - header.count("\n") - 1),
            "message": first["data"][:2500],
        }
    reports = [m["data"] for m in messages if m["severity"] == "information"]
    for report in reports:
        found = re.fullmatch(
            r"'SciMigo\.\w+\."
            + name
            + r"' (?:does not depend on any axioms|depends on axioms: \[([^]]*)\])",
            report,
        )
        if found and not run.returncode:
            deps = set((found[1] or "").split(", ")) - {
                "",
                "propext",
                "Classical.choice",
                "Quot.sound",
            }
            if deps:
                return {"passed": False, "message": "Unfinished proof. Check " + ", ".join(deps)}
            if name == "associative" and not any("act_product" in s for s in reports):
                return {
                    "passed": False,
                    "message": "Valid proof. Use act_product directly for this exercise.",
                }
            return {"passed": True, "message": "Proof verified · no remaining goals"}
    raise ValueError("Lean could not check the proof. Try a shorter proof or repeat setup.")
