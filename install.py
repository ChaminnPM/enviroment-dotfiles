#!/usr/bin/env python3
"""Instalador de enviroment-dotfiles: resuelve el repo, prepara nui y lanza el plan.

No usa Bash ni PowerShell: extrae el binario nui con gzip y ejecuta
`nui install`. En Linux/WSL se ejecuta directo o por stdin
(`curl -fsSL .../install.py | python3 -`, en Windows `irm ... | py -3 -`).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

REPO_URL = os.environ.get("REPO_URL", "https://github.com/ChaminnPM/enviroment-dotfiles.git")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Instala enviroment-dotfiles con nui")
    parser.add_argument("--dry-run", action="store_true", help="muestra el flujo sin red ni cambios")
    parser.add_argument("--verbose", action="store_true", help="muestra el detalle del plan")
    parser.add_argument("--plain", action="store_true", help="salida de texto en vez del panel")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--only", help="ejecuta solo pasos cuyo titulo contenga el texto")
    parser.add_argument("--ref", default=os.environ.get("REPO_REF", "main"), help="rama o tag a instalar")
    parser.add_argument("--repo-url", default=REPO_URL)
    parser.add_argument("--repo-dir", help="checkout ya clonado (por defecto el del propio script)")
    return parser.parse_args(argv)


def verify_checksum(compressed: Path, sums: Path) -> None:
    expected = None
    for line in sums.read_text(encoding="ascii", errors="replace").splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1] == compressed.name:
            expected = fields[0].lower()
            break
    if expected is None or len(expected) != 64:
        raise RuntimeError(f"SHA256SUMS no contiene un hash valido para {compressed.name}")
    actual = hashlib.sha256(compressed.read_bytes()).hexdigest()
    if actual != expected:
        raise RuntimeError(f"checksum incorrecto para {compressed.name}")


def platform_binary() -> str:
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(
        os.environ.get("PROCESSOR_ARCHITECTURE", "").lower() or _machine()
    )
    if arch is None:
        raise RuntimeError(f"arquitectura no soportada: {_machine()}")
    if os.name == "nt":
        return f"nui-windows-{arch}.exe.gz"
    if sys.platform.startswith("linux"):
        return f"nui-linux-{arch}.gz"
    if sys.platform == "darwin":
        return f"nui-darwin-{arch}.gz"
    raise RuntimeError(f"plataforma no soportada: {sys.platform}")


def _machine() -> str:
    if hasattr(os, "uname"):
        return os.uname().machine.lower()
    return os.environ.get("PROCESSOR_ARCHITECTURE", "").lower()


def project_dir() -> Path:
    base = os.environ.get("DOTFILES_HOME") or Path.home()
    return Path(base) / ".config" / "enviroment-dotfiles"


def _script_root() -> Path | None:
    """Directorio del checkout cuando install.py es un archivo (no stdin).

    Al leer de stdin, CPython define __file__ = "<stdin>", que en Windows es un
    nombre de ruta invalido (WinError 123).
    """
    name = globals().get("__file__") or ""
    if not name or name.startswith("<"):
        return None
    try:
        return Path(name).resolve().parent
    except OSError:
        return None


def _repo_slug(url: str) -> str:
    path = url.rstrip("/").removesuffix(".git")
    parts = path.split("://", 1)[-1].split("/")
    return "/".join(parts[-2:])


def fetch_tarball(target: Path, args: argparse.Namespace) -> None:
    """Alternativa a `git clone` cuando git no esta instalado (curl | python3)."""
    import io
    import tarfile

    url = f"https://api.github.com/repos/{_repo_slug(args.repo_url)}/tarball/{args.ref or 'main'}"
    request = urllib.request.Request(url, headers={"User-Agent": "dotfiles-installer"})
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = response.read()
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        root = archive.getmembers()[0].name.split("/", 1)[0] + "/"
        for member in archive.getmembers():
            if not member.name.startswith(root):
                continue
            member.name = member.name[len(root):]
            if member.name:
                try:
                    archive.extract(member, target, filter="data")
                except TypeError:  # Python < 3.11.4 sin el parametro filter
                    archive.extract(member, target)


def prepare_repo(args: argparse.Namespace) -> Path:
    if args.repo_dir:
        return Path(args.repo_dir).expanduser().resolve()
    local = _script_root()
    if local and (local / "plan.json").is_file() and (local / "bin" / "SHA256SUMS").is_file():
        return local
    target = project_dir() / "src"
    if (target / "plan.json").is_file():
        # Sin esto, una corrida posterior reutiliza codigo viejo del checkout.
        if (target / ".git").is_dir() and shutil.which("git"):
            subprocess.run(
                ["git", "-C", str(target), "pull", "--ff-only", "--quiet"],
                check=False,
                capture_output=True,
            )
        return target
    if not shutil.which("git"):
        print(f"git no disponible; se descarga {args.repo_url} ({args.ref}) como tarball")
        fetch_tarball(target, args)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    argv = ["git", "clone", "--depth", "1"]
    if args.ref and args.ref != "main":
        argv += ["--branch", args.ref]
    argv += [args.repo_url, str(target)]
    if subprocess.run(argv, check=False).returncode != 0:
        raise RuntimeError(f"No se pudo clonar {args.repo_url}")
    return target


def install_nui(repo: Path, temp: Path) -> Path:
    compressed = repo / "bin" / platform_binary()
    verify_checksum(compressed, repo / "bin" / "SHA256SUMS")
    executable = temp / ("nui.exe" if os.name == "nt" else "nui")
    with gzip.open(compressed, "rb") as source, executable.open("wb") as destination:
        shutil.copyfileobj(source, destination)
    if os.name != "nt":
        executable.chmod(0o700)
    managed = project_dir() / "bin"
    managed.mkdir(parents=True, exist_ok=True)
    target = managed / executable.name
    shutil.copy2(executable, target)
    return target


def install(args: argparse.Namespace) -> int:
    repo = prepare_repo(args)
    with tempfile.TemporaryDirectory(prefix="dotfiles-nui-") as temp_name:
        temp = Path(temp_name)
        nui = install_nui(repo, temp)
        command = [str(nui), "install", "--plan", str(repo / "plan.json")]
        if args.plain or args.verbose:
            command.append("--plain")
        if args.non_interactive:
            command.append("--non-interactive")
        if args.no_color:
            command.append("--no-color")
        if args.only:
            command.extend(("--only", args.only))
        env = os.environ.copy()
        env["REPO_DIR"] = str(repo)
        env["DOTFILES_PY"] = sys.executable
        env["DOTFILES_HOME"] = str(os.environ.get("DOTFILES_HOME") or Path.home())
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["PATH"] = str(temp) + os.pathsep + env.get("PATH", "")
        try:
            sys.path.insert(0, str(repo / "scripts"))
            from dotfiles_lib import common  # noqa: PLC0415 - depende del repo ya resuelto

            common.env_path_add(project_dir() / "bin")
        except ImportError:
            pass
        return subprocess.run(command, cwd=repo, env=env, check=False).returncode


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if sys.version_info < (3, 9):
        print("Se requiere Python 3.9 o superior.", file=sys.stderr)
        return 2
    if args.dry_run:
        print("DRY-RUN: no se usara la red ni se modificara el sistema.")
        print(f"1. Resolver el repo ({args.repo_url}, ref {args.ref}) o usar el checkout local.")
        print(f"2. Verificar bin/SHA256SUMS y extraer {platform_binary()}.")
        print("3. Ejecutar plan.json schema 2 con kinds nativos de nui.")
        return 0
    try:
        return install(args)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Fallo la instalacion: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
