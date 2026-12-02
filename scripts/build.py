#!/usr/bin/env python3
"""Compila nui para todas las plataformas y actualiza bin/SHA256SUMS y bin/VERSION."""

from __future__ import annotations

import gzip
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
BIN = ROOT / "bin"
TARGETS = (
    ("linux", "amd64"),
    ("linux", "arm64"),
    ("darwin", "amd64"),
    ("darwin", "arm64"),
    ("windows", "amd64"),
    ("windows", "arm64"),
)


def build() -> int:
    BIN.mkdir(exist_ok=True)
    sums: list[str] = []
    version = (UI / "VERSION").read_text(encoding="ascii").strip()
    with tempfile.TemporaryDirectory(prefix="dotfiles-build-") as temp_name:
        temp = Path(temp_name)
        for goos, goarch in TARGETS:
            name = f"nui-{goos}-{goarch}" + (".exe" if goos == "windows" else "")
            plain = temp / name
            env = os.environ.copy()
            env.update(GOOS=goos, GOARCH=goarch, CGO_ENABLED="0")
            print(f"building {name}")
            subprocess.run(
                ["go", "build", "-trimpath", "-ldflags=-s -w", "-o", str(plain), "."],
                cwd=UI,
                env=env,
                check=True,
            )
            target = BIN / f"{name}.gz"
            with plain.open("rb") as source, gzip.open(target, "wb", compresslevel=9) as out:
                shutil.copyfileobj(source, out)
            sums.append(f"{hashlib.sha256(target.read_bytes()).hexdigest()}  {target.name}")
    (BIN / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="ascii")
    (BIN / "VERSION").write_text(version + "\n", encoding="ascii")
    print(f"nui {version}: {len(sums)} binarios en {BIN}")
    return 0


if __name__ == "__main__":
    sys.exit(build())
