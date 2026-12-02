# Plataformas soportadas

| Plataforma | Estado | Instalador |
|---|---|---|
| Linux (Debian/Ubuntu, Fedora/RHEL, Arch, openSUSE, Alpine) | Soportado | `curl -fsSL .../install.py \| python3 -` (Python 3.9+; detecta `apt-get`, `dnf`, `pacman`, `zypper` o `apk`) |
| WSL 1 / WSL 2 | Soportado | El mismo one-liner de `install.py`; se trata como Linux |
| Windows nativo (10 22H2+ / 11, x64) | Soportado | `irm .../install.py \| python -` (con Python 3.9+; ver [`WINDOWS.md`](WINDOWS.md)) |
| Windows nativo ARM64 | Best-effort | Mismo instalador; no se prueba en CI |
| macOS | No soportado | — |
| BSD / otros Unix | No soportado | — |

Los prerequisitos mínimos (Python, git, curl) y sus comandos están en el
[README](../README.md#prerequisitos).

Los **datos** son comunes a todas las plataformas (`config/opencode/**`,
`config/theme/*.env` —el activo se elige en el paso `Tema` o con `set-theme`—,
`config/ssh/known_hosts`, `config/alacritty/*`, `config/nvim/*`,
`config/lazygit/*`, `config/oh-my-posh/*` y `config/windows-terminal/*`); lo que
cambia es el motor. El contrato esta en [`STEPS.md`](STEPS.md).

## Verificacion en CI

- **Python**: `py_compile` de `scripts/**/*.py`, validacion de `plan.json`
  (schema 2, 18 pasos, `argv` -> `scripts/dotfiles.py`) y la suite
  `tests/python/`.
- **Go**: `go vet`, `go test ./...` de `ui/` y build cruzado (`linux`,
  `windows`, `darwin`; amd64/arm64) con `scripts/build.py`, que ademas
  reescribe `bin/SHA256SUMS`.
- **Windows** (`windows-latest`): el mismo gate Go/Python y `install.py
  --dry-run`; la instalacion real se valida en Windows Sandbox
  (`docs/WINDOWS.md`).

## macOS (no soportado)

`nui` compila para darwin (`scripts/build.py` ya genera los binarios), pero el
motor Python instala paquetes con gestores Linux y asume `bash`/`fc-cache`.
Portarlo queda fuera del alcance.

## Reportar un problema

Incluye plataforma y version (`uname -a`; en Windows `[Environment]::OSVersion`),
el gestor de paquetes, la salida de `python3 install.py --dry-run` y los logs
(`~/.config/enviroment-dotfiles/logs`). Revisa que no haya datos privados antes
de adjuntarlos.
