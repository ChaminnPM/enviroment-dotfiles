#!/usr/bin/env python3
"""CI local: compila Python, valida el plan y ejecuta los tests Go.

Uso:
  python3 scripts/ci.py lint     # sintaxis Python + go vet + go test + plan
  python3 scripts/ci.py build    # compila nui para todas las plataformas
"""

from __future__ import annotations

import json
import py_compile
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"


def _python_files() -> list[Path]:
    return sorted(
        path
        for base in (ROOT / "scripts", ROOT / "config" / "opencode" / "scripts")
        if base.is_dir()
        for path in base.rglob("*.py")
    )


def check_plan() -> None:
    plan = json.loads((ROOT / "plan.json").read_text(encoding="utf-8"))
    if plan.get("schema") != 2:
        raise SystemExit("plan.json: schema debe ser 2")
    steps = plan.get("steps") or []
    if len(steps) < 18:
        raise SystemExit(f"plan.json: se esperaban 18 pasos, hay {len(steps)}")
    for index, step in enumerate(steps, start=1):
        if step.get("kind") != "run":
            raise SystemExit(f"plan.json paso {index}: kind inesperado {step.get('kind')!r}")
        argv = step.get("argv") or []
        if len(argv) < 3 or argv[1] != "scripts/dotfiles.py":
            raise SystemExit(f"plan.json paso {index}: argv no invoca scripts/dotfiles.py")
        for form in step.get("inputs") or []:
            if form.get("type") not in ("input", "password", "confirm", "select", "key"):
                raise SystemExit(f"plan.json paso {index}: tipo de input {form.get('type')!r}")


def lint() -> int:
    for path in _python_files():
        py_compile.compile(str(path), doraise=True)
    for path in (ROOT / "scripts" / "dotfiles.py", ROOT / "install.py", ROOT / "scripts" / "ci.py"):
        py_compile.compile(str(path), doraise=True)
    check_plan()
    version = (UI / "VERSION").read_text(encoding="ascii").strip()
    if f'nuiVersion = "{version}"' not in (UI / "main.go").read_text(encoding="utf-8"):
        raise SystemExit("ui/VERSION y nuiVersion en main.go no coinciden")
    subprocess.run(["go", "vet", "./..."], cwd=UI, check=True)
    subprocess.run(["go", "test", "./..."], cwd=UI, check=True)
    subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests/python"],
        cwd=ROOT,
        check=True,
    )
    for launcher in ("install.sh", "install.ps1", "install.cmd"):
        if (ROOT / launcher).exists():
            raise SystemExit(f"{launcher} no debe existir: install.py es el unico launcher")
    print("lint: OK")
    return 0


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else "lint"
    if mode == "lint":
        return lint()
    if mode == "build":
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "build.py")], check=False).returncode
    print(f"modo desconocido: {mode}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
