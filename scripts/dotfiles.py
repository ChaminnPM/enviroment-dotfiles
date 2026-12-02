#!/usr/bin/env python3
"""Punto de entrada del motor Python de enviroment-dotfiles.

Lo invoca plan.json paso a paso (nui install) y los wrappers del usuario.
No se apoya en Bash ni PowerShell: las capas de shell son datos generados.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotfiles_lib import common, identity, packages, sync, theme, verify  # noqa: E402
from dotfiles_lib.common import PATHS, log, warn  # noqa: E402


def cmd_sudo() -> int:
    if PATHS.is_windows or os.geteuid() == 0 or not common.have("sudo"):
        log("Sin sudo: el gestor de paquetes se ejecutara como usuario actual")
        return 0
    if common.run_capture(["sudo", "-n", "true"])[0] == 0:
        log("Credenciales sudo OK")
        return 0
    secret = (common.read_results().get("sudo_password") or os.environ.get("SUDO_PASSWORD") or "").rstrip("\r\n")
    if not secret:
        warn("No se capturo la contrasena; los pasos apt usaran fallback user-space")
        return 1
    check = subprocess.run(
        ["sudo", "-S", "-p", "", "-v"], input=secret + "\n", text=True, capture_output=True, check=False
    )
    if check.returncode != 0:
        warn("Contrasena de sudo incorrecta o sudo no disponible")
        return 1
    state = Path(os.environ.get("NUI_STATE_DIR", PATHS.state_dir))
    state.mkdir(parents=True, exist_ok=True)
    os.chmod(state, 0o700)
    passfile = state / "sudo-pass"
    passfile.write_text(secret + "\n", encoding="utf-8")
    os.chmod(passfile, 0o600)
    log("Credenciales sudo guardadas temporalmente")
    return 0


def cmd_theme() -> int:
    selected = (common.read_results().get("tema") or os.environ.get("THEME") or "").strip()
    name = selected.split()[0] if selected else ""
    if name and not theme.valid_name(name):
        warn(f"seleccion de tema no valida ('{name}'); se usa el tema activo")
        name = ""
    if not name:
        name = theme.active_name()
    path = PATHS.theme_src / f"{name}.env"
    if not path.is_file():
        warn(f"No existe {path}")
        return 1
    common.set_user_env("THEME_ENV_FILE", str(path))
    tokens, path = theme.load(name)
    tokens["__file"] = str(path)
    log(f"Tema seleccionado: {name}")
    return theme.apply("all", tokens)


def cmd_theme_font() -> int:
    tokens, _ = theme.load()
    return 0 if theme.ensure_font(tokens) else 1


def cmd_theme_alacritty() -> int:
    tokens, _ = theme.load()
    return theme.apply("alacritty", tokens)


def cmd_identity() -> int:
    return identity.setup()


def cmd_ssh_register() -> int:
    return identity.register()


SYNC_HELP = """Uso: sync-dotfiles [pull|push|doctor] [--dry-run] [--delete] [--help]

  pull     trae el repo (HTTPS) y aplica los assets publicos
  push     sube los assets publicos al repo (requiere SSH de GitHub)
  doctor   verifica el entorno sin modificar nada (default: pull)
  --delete permite borrar archivos extra en el destino (opt-in)"""


def cmd_sync(args: list[str]) -> int:
    if any(a in ("-h", "--help") for a in args):
        print(SYNC_HELP)
        return 0
    mode = "pull"
    for arg in args:
        if arg in ("pull", "push", "doctor"):
            mode = arg
        elif arg == "--dry-run":
            os.environ["NUI_DRY_RUN"] = "1"
        elif arg == "--delete":
            os.environ["SYNC_DELETE"] = "1"
        elif arg not in ("--verbose", "verbose", "v"):
            warn(f"argumento desconocido: {arg}")
    if mode == "pull":
        return sync.pull()
    if mode == "push":
        return sync.push()
    return sync.doctor()


def cmd_set_theme(args: list[str]) -> int:
    flags = {arg for arg in args if arg.startswith("-")}
    names = [arg for arg in args if not arg.startswith("-")]
    known = {"--dry-run", "--no-reload", "--no-windows", "--list", "-h", "--help"}
    unknown = flags - known
    if unknown:
        warn(f"opcion desconocida: {', '.join(sorted(unknown))}")
        return 1
    if "-h" in flags or "--help" in flags:
        print("Uso: set-theme [--list|--dry-run|--no-windows|--no-reload] [<tema>]")
        return 0
    if "--list" in flags:
        return theme.list_themes()
    if not names:
        print("Uso: set-theme [--list|--dry-run|--no-windows|--no-reload] [<tema>]")
        return 1
    if "--no-windows" in flags:
        os.environ["DOTFILES_SET_THEME_NO_WINDOWS"] = "1"
    return theme.set_theme(
        names[-1], dry_run="--dry-run" in flags, no_reload="--no-reload" in flags
    )


COMMANDS = {
    "sudo": cmd_sudo,
    "deps": packages.deps,
    "custom": packages.custom,
    "node": packages.node,
    "nvm-update": packages.nvm_update,
    "opencode": packages.opencode,
    "restore": packages.restore,
    "graphify": packages.graphify,
    "omb": packages.oh_my_bash,
    "herdr": packages.herdr,
    "wrappers": packages.wrappers,
    "persist": packages.persist,
    "verify": verify.run,
    "theme": cmd_theme,
    "theme-font": cmd_theme_font,
    "theme-alacritty": cmd_theme_alacritty,
    "identity": cmd_identity,
    "ssh-register": cmd_ssh_register,
    "sync": cmd_sync,
    "set-theme": cmd_set_theme,
    "list-themes": theme.list_themes,
}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print("Uso: dotfiles.py <comando> [args]")
        print("Comandos: " + ", ".join(sorted(COMMANDS)))
        return 0 if len(argv) >= 2 else 2
    name, rest = argv[1], argv[2:]
    command = COMMANDS.get(name)
    if command is None:
        warn(f"comando desconocido: {name}")
        return 2
    try:
        if name in ("sync", "set-theme"):
            return int(command(rest))  # type: ignore[operator]
        return int(command())  # type: ignore[call-arg]
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError) as exc:
        warn(f"{name}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
