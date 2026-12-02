"""Verificacion final del entorno instalado."""

from __future__ import annotations

import os
import shutil
import subprocess

from . import common, packages, theme
from .common import PATHS, log, warn


def _limited(argv: list[str], timeout: int) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            argv, text=True, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def run() -> int:
    failed = 0
    if not PATHS.is_windows:
        for directory in (PATHS.local_bin, PATHS.home / ".opencode" / "bin", PATHS.home / ".herdr" / "bin"):
            if str(directory) not in os.environ.get("PATH", "").split(os.pathsep):
                os.environ["PATH"] = f"{directory}{os.pathsep}{os.environ.get('PATH', '')}"
    checks = (
        ("OpenCode", "opencode"),
        ("herdr", "herdr"),
        ("Node", "node"),
        ("npm", "npm"),
        ("Neovim", "nvim"),
    )
    for label, binary in checks:
        if not packages.check_binary(label, binary):
            failed = 1
    if not (common.have("cc") or common.have("gcc")):
        warn("Compilador C no encontrado (nvim-treesitter/LazyVim)")
        failed = 1
    else:
        log("Compilador C OK")
    common.progress(95)

    nvim = common.which("nvim")
    if nvim:
        version = common.command_version(nvim, ["--version"])
        if common.version_tuple(version) <= (0, 11, 2):
            warn(f"Neovim {version or '?'} no supera la version requerida 0.11.2")
            failed = 1

    if not PATHS.is_windows:
        envfile = PATHS.env_file
        ok = envfile.is_file() and envfile.stat().st_size > 0
        for path, header, footer, needle in (
            (PATHS.home / ".bashrc", packages.ENV_HEADER, packages.ENV_FOOTER, str(envfile)),
            (PATHS.home / ".profile", packages.PROFILE_HEADER, packages.PROFILE_FOOTER, str(envfile)),
            (PATHS.home / ".bash_profile", packages.BASH_PROFILE_HEADER, packages.BASH_PROFILE_FOOTER, ".bashrc"),
        ):
            body = common.block_body(path, header, footer)
            if not body or needle not in body:
                ok = False
        if ok:
            log("Bloques de arranque de shell con contenido")
        else:
            warn("Bloques de arranque vacios/incompletos; relanza 'Persistencia de entorno'")
            failed = 1

        result = _limited(
            [
                "env", "-i", f"HOME={PATHS.home}", f"USER={os.environ.get('USER', 'user')}", "PATH=/usr/bin:/bin",
                "bash", "-lc", 'case ":$PATH:" in *":$HOME/.local/bin:"*) exit 0;; *) exit 1;; esac',
            ],
            15,
        )
        if result and result.returncode == 0:
            log("bash -lc carga el PATH persistido")
        else:
            warn("bash -lc no cargo el PATH persistido")
            failed = 1

    wrapper = PATHS.local_bin / "sync-dotfiles"
    if wrapper.is_file():
        log("Ejecutando sync-dotfiles doctor")
        result = _limited([str(wrapper), "doctor"], 25)
        if result:
            for line in ((result.stdout or "") + (result.stderr or "")).splitlines()[-20:]:
                log(line)
        else:
            warn("Doctor no termino a tiempo")
    elif not PATHS.is_windows:
        warn("sync-dotfiles no instalado")

    tokens = None
    try:
        tokens, _ = theme.load()
    except RuntimeError as exc:
        warn(str(exc))
    if tokens and tokens.get("THEME_NAME"):
        log(f"Tema activo: {tokens['THEME_NAME']} ({tokens['THEME_FONT_FAMILY']})")
    common.progress(100)
    if failed:
        warn("Hay herramientas pendientes; revisa los avisos del reporte")
        return 1
    log("Verificacion final OK")
    return 0
