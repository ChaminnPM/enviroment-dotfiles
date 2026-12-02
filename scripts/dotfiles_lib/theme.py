"""Tema canonico: carga de tokens, capas generadas, fuente Nerd y manifiesto.

Fuente unica de verdad: config/theme/<nombre>.env. Este modulo sustituye a
scripts/apply-theme.sh, scripts/set-theme.sh y scripts/lib/theme.sh sin invocar
Bash ni PowerShell: las capas de Windows se escriben como datos desde Python.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import common
from .common import PATHS, log, warn

TOKEN_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

# Marcadores historicos: se conservan identicos para no duplicar bloques en
# archivos que ya gestionaba la version Bash.
THEME_HEADER = "# >>> dotfiles-theme (apply-theme.sh) - no editar"
THEME_FOOTER = "# <<< dotfiles-theme"

DEFAULTS = {
    "THEME_NAME": "dracula",
    "THEME_BG": "#282a36",
    "THEME_BLACK_DARKER": "#21222c",
    "THEME_CURRENT": "#44475a",
    "THEME_FG": "#f8f8f2",
    "THEME_COMMENT": "#6272a4",
    "THEME_RED": "#ff5555",
    "THEME_GREEN": "#50fa7b",
    "THEME_ORANGE": "#ffb86c",
    "THEME_YELLOW": "#f1fa8c",
    "THEME_PURPLE": "#bd93f9",
    "THEME_PINK": "#ff79c6",
    "THEME_CYAN": "#8be9fd",
    "THEME_CURSOR": "#f8f8f2",
    "THEME_SELECTION_BG": "#44475a",
    "THEME_SELECTION_FG": "#f8f8f2",
    "THEME_ACCENT": "#bd93f9",
    "THEME_ACCENT_2": "#ff79c6",
    "THEME_BRIGHT_BLACK": "#6272a4",
    "THEME_BRIGHT_RED": "#ff6e6e",
    "THEME_BRIGHT_GREEN": "#69ff94",
    "THEME_BRIGHT_YELLOW": "#ffffa5",
    "THEME_BRIGHT_BLUE": "#d6acff",
    "THEME_BRIGHT_MAGENTA": "#ff92df",
    "THEME_BRIGHT_CYAN": "#a4ffff",
    "THEME_BRIGHT_WHITE": "#ffffff",
    "THEME_DIFF_ADD_BG": "#2d433e",
    "THEME_DIFF_DELETE_BG": "#422f3a",
    "THEME_BORDER": "#5c5d65",
    "THEME_NVIM_BG_LIGHT": "#383a45",
    "THEME_NVIM_BG_D": "#242631",
    "THEME_NVIM_LIGHT_GREY": "#9ea7c3",
    "THEME_DIFF_CHANGE_BG": "#34414e",
    "THEME_DIFF_TEXT_BG": "#3d5461",
    "THEME_FONT_FAMILY": "JetBrainsMono Nerd Font",
    "THEME_FONT_SIZE": "10.0",
    "THEME_WT_ACRYLIC": "true",
    "THEME_WT_OPACITY": "70",
    "THEME_ALACRITTY_OPACITY": "0.7",
    "THEME_NERD_VERSION": "v3.4.0",
    "THEME_NERD_REPO_URL": "https://github.com/ryanoasis/nerd-fonts",
    "THEME_NERD_ASSET": "JetBrainsMono.zip",
    "THEME_OMB_THEME": "vscode",
    "THEME_OMP_THEME": "vscode",
    "THEME_BAT_THEME": "Dracula",
    "THEME_EZA_COLORS": "",
    "THEME_FZF_OPTS": "",
}

THEME_DIRS = (
    lambda: PATHS.theme_src,
    lambda: PATHS.opencode / "theme",
    lambda: PATHS.project / "theme",
)


# ------------------------------------------------------------- descubrimiento


def _theme_dirs() -> list[Path]:
    return [d() for d in THEME_DIRS]


def available_names() -> list[str]:
    names: set[str] = set()
    for directory in _theme_dirs():
        if not directory.is_dir():
            continue
        names.update(p.stem for p in directory.glob("*.env") if p.is_file())
    return sorted(names)


def valid_name(name: str) -> bool:
    return bool(name) and bool(SAFE_NAME.match(name)) and name in available_names()


def _manifest_env_file() -> str:
    try:
        return str(common.read_json(PATHS.manifest).get("env_file", ""))
    except (OSError, ValueError):
        return ""


def env_file(override: str | Path | None = None) -> Path | None:
    candidates = [
        override,
        os.environ.get("THEME_ENV_FILE"),
        common.get_user_env("THEME_ENV_FILE"),
        _manifest_env_file(),
        PATHS.theme_src / "dracula.env",
        PATHS.opencode / "theme" / "dracula.env",
        PATHS.project / "theme" / "dracula.env",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return path
    return None


def active_name() -> str:
    path = env_file()
    if path and valid_name(path.stem):
        return path.stem
    bashrc = PATHS.home / ".bashrc"
    if bashrc.is_file():
        for line in bashrc.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("export THEME_ENV_FILE="):
                raw = line.split("=", 1)[1].strip().strip("\"'")
                if valid_name(Path(raw).stem):
                    return Path(raw).stem
    if valid_name(Path(_manifest_env_file()).stem):
        return Path(_manifest_env_file()).stem
    return "dracula"


def _parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def load(name: str | None = None) -> tuple[dict[str, str], Path]:
    path = env_file(PATHS.theme_src / f"{name}.env" if name else None)
    if not path:
        raise RuntimeError("No se encontro config/theme/*.env")
    tokens = dict(DEFAULTS)
    tokens.update(_parse_env(path))
    if not tokens.get("THEME_NAME"):
        tokens["THEME_NAME"] = path.stem
    tokens["__file"] = str(path)
    return tokens, path


# ------------------------------------------------------------------ plantillas


def render_text(text: str, tokens: dict[str, str]) -> str:
    return TOKEN_RE.sub(lambda m: tokens.get(m.group(1), m.group(0)), text)


def render_file(path: Path, tokens: dict[str, str]) -> str:
    return render_text(path.read_text(encoding="utf-8"), tokens)


def _unresolved(text: str) -> list[str]:
    return sorted(set(TOKEN_RE.findall(text)))


# --------------------------------------------------------------- escribidores


def _backup(path: Path) -> None:
    common.backup(path)


def _write_generated(path: Path, text: str, mode: int = 0o644) -> bool:
    missing = _unresolved(text)
    if missing:
        warn(f"Plantilla con tokens sin resolver ({', '.join(missing)}); no se escribio {path}")
        return False
    _backup(path)
    common.atomic_write(path, text, mode)
    return True


def _managed(path: Path, body: str, mode: int | None = None, position: str = "append") -> bool:
    return common.managed_block(path, THEME_HEADER, THEME_FOOTER, body, position, mode)


def _generated_else_keep(path: Path, text: str) -> bool:
    """Escribe solo si no existe o si lleva el sello generado (nunca pisa algo manual)."""
    if path.is_file() and "Generado por" not in path.read_text(encoding="utf-8", errors="ignore"):
        warn(f"{path} no esta gestionado; no se sobrescribe")
        return False
    return _write_generated(path, text)


# ---------------------------------------------------------------- manifiesto


def write_manifest(tokens: dict[str, str], layers: dict[str, str]) -> None:
    data = {
        "theme": tokens["THEME_NAME"],
        "font": tokens["THEME_FONT_FAMILY"],
        "nerd_version": tokens["THEME_NERD_VERSION"],
        "applied": common_now(),
    }
    if layers:
        data["layers"] = layers
    data["env_file"] = tokens["__file"]
    try:
        common.write_json(PATHS.manifest, data)
    except OSError as exc:
        warn(f"No se pudo escribir {PATHS.manifest}: {exc}")


def common_now() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------- capas


def _alacritty(tokens: dict[str, str]) -> str | None:
    out = (
        PATHS.appdata / "alacritty" / "alacritty.toml"
        if PATHS.is_windows
        else PATHS.home / ".config" / "alacritty" / "alacritty.toml"
    )
    if not PATHS.is_windows and not common.have("alacritty") and not out.is_file():
        log("Alacritty no detectado; paso omitido")
        return None
    if out.is_file() and "Generado por scripts/apply-theme" not in out.read_text(encoding="utf-8", errors="ignore"):
        log(f"Existe config de Alacritty no gestionada en {out}; no se sobrescribe")
        return None
    values = dict(tokens)
    if PATHS.is_windows:
        values.update(THEME_WSL_WORKDIR=str(PATHS.home), THEME_WSL_DISTRO="Debian", THEME_WSL_HOME="~")
        values["THEME_ALACRITTY_OPACITY"] = "1.0"
        overlay = PATHS.repo / "config" / "alacritty" / "windows-wsl.toml.tpl"
    else:
        values.update(
            THEME_WSL_WORKDIR=os.environ.get("THEME_WSL_WORKDIR", f"C:\\Users\\{os.environ.get('USER', '')}"),
            THEME_WSL_DISTRO=os.environ.get("THEME_WSL_DISTRO", "Debian"),
            THEME_WSL_HOME=os.environ.get("THEME_WSL_HOME", str(PATHS.home)),
        )
        overlay = PATHS.repo / "config" / "alacritty" / (
            "windows-wsl.toml.tpl" if PATHS.is_wsl else "linux.toml.tpl"
        )
    text = render_file(PATHS.repo / "config" / "alacritty" / "common.toml.tpl", values)
    text += "\n" + render_file(overlay, values)
    if not _write_generated(out, text):
        return None
    log(f"Config de Alacritty aplicada ({out})")
    return str(out)


def _shell(tokens: dict[str, str]) -> str | None:
    rc = PATHS.home / ".bashrc"
    if not rc.exists():
        common.atomic_write(rc, "", 0o644)
    py = "python3"
    body = "\n".join(
        [
            f"export THEME_NAME='{tokens['THEME_NAME']}'",
            f"export THEME_ENV_FILE='{tokens['__file']}'",
            f"export THEME_BG='{tokens['THEME_BG']}'",
            f"export THEME_FG='{tokens['THEME_FG']}'",
            f"export BAT_THEME='{tokens['THEME_BAT_THEME']}'",
            f"export EXA_COLORS='{tokens['THEME_EZA_COLORS']}'",
            f"export EZA_COLORS='{tokens['THEME_EZA_COLORS']}'",
            f"export FZF_DEFAULT_OPTS='{tokens['THEME_FZF_OPTS']}'",
        ]
    )
    dircolors = PATHS.theme_src / f"{tokens['THEME_NAME']}.dircolors"
    if dircolors.is_file():
        body += (
            f"\nexport THEME_DIRCOLORS_FILE='{dircolors}'"
            "\nif command -v dircolors >/dev/null 2>&1; then eval \"$(dircolors -b \"$THEME_DIRCOLORS_FILE\")\"; fi"
        )
    else:
        body += '\nif command -v dircolors >/dev/null 2>&1; then eval "$(dircolors -b)"; fi'
    body += (
        "\nset-theme() {\n"
        f"  DOTFILES_SET_THEME_VIA_FUNCTION=1 {py} \"{PATHS.repo / 'scripts' / 'dotfiles.py'}\" set-theme \"$@\" &&\n"
        '  source <(sed -n "/^# >>> dotfiles-theme/,/^# <<</p" "$HOME/.bashrc")\n'
        "}"
    )
    if not _managed(rc, body):
        warn("~/.bashrc tiene un bloque de tema incompleto; no se modifico")
        return None
    log("Paleta aplicada a ~/.bashrc (bat/eza/fzf/ls)")
    return str(rc)


GIT_THEME = """# Generado por apply-theme (tema {THEME_NAME}). No editar a mano.
[color]
    ui = auto
[color "branch"]
    current = "{THEME_GREEN} bold"
    local = "{THEME_PURPLE}"
    remote = "{THEME_PINK}"
    upstream = "{THEME_CYAN}"
    plain = "{THEME_FG}"
[color "diff"]
    meta = "{THEME_PURPLE} bold"
    frag = "{THEME_CYAN}"
    func = "{THEME_YELLOW}"
    old = "{THEME_RED}"
    new = "{THEME_GREEN}"
    commit = "{THEME_YELLOW}"
    whitespace = "{THEME_RED} reverse"
[color "status"]
    added = "{THEME_GREEN}"
    changed = "{THEME_YELLOW}"
    untracked = "{THEME_PINK}"
    branch = "{THEME_GREEN} bold"
    nobranch = "{THEME_RED} bold"
    localBranch = "{THEME_GREEN}"
    remoteBranch = "{THEME_CYAN}"
[color "decorate"]
    HEAD = "{THEME_CYAN} bold"
    branch = "{THEME_GREEN} bold"
    remoteBranch = "{THEME_PURPLE}"
    tag = "{THEME_YELLOW} bold"
    stash = "{THEME_PINK}"
    grafted = "{THEME_RED} bold"
[color "interactive"]
    prompt = "{THEME_CYAN} bold"
    header = "{THEME_FG} bold"
    help = "{THEME_COMMENT}"
    error = "{THEME_RED} bold"
[color "grep"]
    context = "{THEME_FG}"
    filename = "{THEME_PURPLE}"
    function = "{THEME_YELLOW}"
    linenumber = "{THEME_COMMENT}"
    match = "{THEME_GREEN} bold"
    selected = "{THEME_FG}"
    separator = "{THEME_COMMENT}"
[diff]
    colorMoved = zebra
[delta]
    navigate = true
    dark = true
    syntax-theme = ansi
    line-numbers = true
    minus-style = "syntax {THEME_BG}"
    minus-emph-style = "syntax {THEME_DIFF_DELETE_BG}"
    plus-style = "syntax {THEME_BG}"
    plus-emph-style = "syntax {THEME_DIFF_ADD_BG}"
    line-numbers-minus-style = "{THEME_RED}"
    line-numbers-plus-style = "{THEME_GREEN}"
    line-numbers-zero-style = "{THEME_COMMENT}"
    file-style = "{THEME_YELLOW} bold"
    file-decoration-style = "{THEME_COMMENT} ul"
    hunk-header-style = "file line-number syntax"
    hunk-header-decoration-style = "{THEME_COMMENT} box"
"""


def _git(tokens: dict[str, str]) -> str | None:
    out = PATHS.config / "git" / "theme.gitconfig"
    text = re.sub(r"\{([A-Z0-9_]+)\}", lambda m: tokens.get(m.group(1), m.group(0)), GIT_THEME)
    _backup(out)
    common.atomic_write(out, text, 0o644)
    log(f"Colores de git en {out}")
    return str(out)


def _lazygit(tokens: dict[str, str]) -> str | None:
    directory = PATHS.appdata / "lazygit" if PATHS.is_windows else PATHS.home / ".config" / "lazygit"
    if not directory.is_dir():
        log("lazygit no detectado; paso omitido")
        return None
    out = directory / "config.yml"
    if out.is_file() and "Generado por scripts/apply-theme" not in out.read_text(encoding="utf-8", errors="ignore"):
        warn(f"{out} no esta gestionado; no se sobrescribe")
        return None
    text = render_file(PATHS.repo / "config" / "lazygit" / "config.yml.tpl", tokens)
    if not _write_generated(out, text):
        return None
    log(f"lazygit aplicado (tema {tokens['THEME_NAME']})")
    return str(out)


HERDR_BODY = """# Bloque gestionado por apply-theme (tema {THEME_NAME}): el resto del
# archivo (keys, ui, sound) es tuyo.
[theme.custom]
accent = "{THEME_ACCENT}"
# Fondos transparentes: el blur y el color real los aporta el terminal host.
panel_bg = "transparent"
sidebar_bg = "transparent"
active_row_bg = "transparent"
selection_bg = "transparent"
surface0 = "transparent"
surface1 = "transparent"
surface_dim = "{THEME_BORDER}"
overlay0 = "transparent"
overlay1 = "transparent"
mauve = "{THEME_PINK}"
green = "{THEME_GREEN}"
yellow = "{THEME_YELLOW}"
red = "{THEME_RED}"
peach = "{THEME_ORANGE}"
"""


def _herdr_file(cfg: Path, tokens: dict[str, str]) -> bool:
    header = "# >>> dotfiles-theme (herdr) - no editar"
    footer = "# <<< dotfiles-theme"
    if cfg.is_file() and header not in cfg.read_text(encoding="utf-8", errors="ignore"):
        text = cfg.read_text(encoding="utf-8", errors="ignore")
        if "[theme.custom]" in text:
            _backup(cfg)
            kept: list[str] = []
            skip = False
            for line in text.splitlines():
                if re.match(r"^\[theme\.custom\]\s*$", line):
                    skip = True
                    continue
                if skip and line.startswith("["):
                    skip = False
                if not skip:
                    kept.append(line)
            common.atomic_write(cfg, "\n".join(kept) + "\n", common.file_mode(cfg))
    body = re.sub(r"\{([A-Z0-9_]+)\}", lambda m: tokens.get(m.group(1), m.group(0)), HERDR_BODY)
    return common.managed_block(cfg, header, footer, body, "append")


def _herdr(tokens: dict[str, str]) -> str | None:
    cfg = PATHS.home / ".config" / "herdr" / "config.toml"
    if not cfg.parent.exists():
        log("herdr no detectado; paso omitido")
        return None
    if not cfg.is_file():
        common.atomic_write(cfg, '[theme]\nname = "custom"\nauto_switch = false\n', 0o644)
    if not _herdr_file(cfg, tokens):
        warn(f"No se pudo aplicar el bloque de tema a {cfg}")
        return None
    target = windows_user_dir()
    if target:
        _herdr_file(target / ".config" / "herdr" / "config.toml", tokens)
    log(f"herdr aplicado (tema {tokens['THEME_NAME']})")
    return str(cfg)


def _nvim(tokens: dict[str, str]) -> str | None:
    directory = PATHS.home / ".config" / "nvim"
    if not directory.is_dir():
        log("nvim no detectado; paso omitido")
        return None
    out = directory / "lua" / "plugins" / "bamboo.lua"
    text = render_file(PATHS.repo / "config" / "nvim" / "bamboo.lua.tpl", tokens)
    if not _generated_else_keep(out, text):
        return None
    log(f"nvim bamboo.lua aplicado (tema {tokens['THEME_NAME']})")
    target = windows_user_dir()
    if target:
        _generated_else_keep(target / ".config" / "nvim" / "lua" / "plugins" / "bamboo.lua", text)
    return str(out)


def _layer(name: str, directory: Path, template: str, out: Path, tokens: dict[str, str]) -> str | None:
    if not directory.is_dir():
        log(f"{name} no detectado; paso omitido")
        return None
    if out.is_file() and "Generado por scripts/apply-theme" not in out.read_text(encoding="utf-8", errors="ignore"):
        bak = out.with_name(out.name + ".bak-" + common_now()[:10].replace("-", ""))
        if not bak.exists():
            try:
                shutil.copy2(out, bak)
                log(f"{out} no estaba gestionado; migracion unica (backup {bak})")
            except OSError:
                pass
    text = render_file(PATHS.repo / template, tokens)
    if not _write_generated(out, text):
        return None
    log(f"{name} aplicado (tema {tokens['THEME_NAME']})")
    return str(out)


def _tmux(tokens: dict[str, str]) -> str | None:
    directory = PATHS.home / ".config" / "tmux"
    out = directory / "dotfiles-theme.conf"
    if not _layer("tmux", directory, "config/tmux/theme.conf.tpl", out, tokens):
        return None
    conf = directory / "tmux.conf"
    if not conf.exists():
        common.atomic_write(conf, "", 0o644)
    if "dotfiles-theme.conf" not in conf.read_text(encoding="utf-8", errors="ignore"):
        _backup(conf)
        with conf.open("a", encoding="utf-8") as fh:
            fh.write(f'\nsource-file "{out}"\n')
        log(f"tmux.conf: anadido source-file de {out}")
    return str(out)


def _btop(tokens: dict[str, str]) -> str | None:
    directory = PATHS.home / ".config" / "btop"
    out = directory / "themes" / f"{tokens['THEME_NAME']}.theme"
    if not _layer("btop", directory, "config/btop/theme.tpl", out, tokens):
        return None
    conf = directory / "btop.conf"
    if not conf.is_file():
        return str(out)
    text = conf.read_text(encoding="utf-8", errors="ignore")
    line = f'color_theme = "{tokens["THEME_NAME"]}"'
    if re.search(r"^color_theme", text, re.MULTILINE):
        if line in text:
            return str(out)
        _backup(conf)
        text = re.sub(r'^color_theme\s*=\s*"[^"]*"', line, text, flags=re.MULTILINE)
        common.atomic_write(conf, text, common.file_mode(conf))
    else:
        _backup(conf)
        with conf.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    log(f"btop color_theme -> {tokens['THEME_NAME']}")
    return str(out)


# --------------------------------------------------------------- OpenCode


def set_cli_theme(cli: Path, name: str) -> bool:
    if not cli.is_file():
        log(f"{cli} no existe; omitido")
        return False
    try:
        data = common.read_json(cli)
    except (OSError, ValueError):
        warn(f"No se pudo leer {cli} (JSON invalido); no se toco")
        return False
    theme = data.get("theme")
    if not isinstance(theme, dict):
        theme = {}
        data["theme"] = theme
    if theme.get("name") == name:
        return True
    theme["name"] = name
    theme.setdefault("mode", "dark")
    try:
        common.write_json(cli, data)
    except OSError as exc:
        warn(f"No se pudo escribir {cli}: {exc}")
        return False
    log(f"OpenCode cli.json: theme.name={name} ({cli})")
    return True


def _sync_opencode_themes(directory: Path) -> None:
    src = PATHS.repo / "config" / "opencode" / "themes"
    if not src.is_dir():
        return
    if not directory.parent.is_dir():
        return
    directory.mkdir(parents=True, exist_ok=True)
    changed = False
    for item in sorted(src.glob("*.json")):
        dst = directory / item.name
        if dst.is_file() and dst.read_bytes() == item.read_bytes():
            continue
        _backup(dst)
        shutil.copy2(item, dst)
        changed = True
    if changed:
        log(f"OpenCode themes/*.json sincronizados en {directory}")


def _opencode(tokens: dict[str, str]) -> str | None:
    cli = PATHS.opencode / "cli.json"
    _sync_opencode_themes(PATHS.opencode / "themes")
    target = windows_user_dir()
    if target:
        _sync_opencode_themes(target / ".config" / "opencode" / "themes")
        set_cli_theme(target / ".config" / "opencode" / "cli.json", tokens["THEME_NAME"])
    if not cli.is_file():
        return None
    set_cli_theme(cli, tokens["THEME_NAME"])
    return str(cli)


# ------------------------------------------------------------ Windows nativo


def _ps_profiles() -> list[Path]:
    docs = PATHS.documents
    return [
        docs / "PowerShell" / "Microsoft.PowerShell_profile.ps1",
        docs / "WindowsPowerShell" / "Microsoft.PowerShell_profile.ps1",
    ]


def _ps_profile_block(header: str, footer: str, body: str) -> bool:
    ok = True
    for profile in _ps_profiles():
        if not profile.is_file():
            common.atomic_write(profile, "# perfil de PowerShell gestionado por enviroment-dotfiles\n", 0o644)
        if not common.managed_block(profile, header, footer, body, "append"):
            warn(f"Perfil sin bloque gestionado (o incompleto): {profile}")
            ok = False
    return ok


def _ps_theme_body(tokens: dict[str, str]) -> str:
    def q(value: str) -> str:
        return value.replace("'", "''")

    set_theme_fn = f"""# Set-Theme: aplica un tema (config\\theme\\<nombre>.env) y refresca el bloque
# dotfiles-theme del perfil EN ESTA consola.
function Set-Theme {{
    param([Parameter(Mandatory = $true, Position = 0)][string]$Name)
    $repo = '{q(str(PATHS.repo))}'
    & {q(_py_exe())} (Join-Path $repo 'scripts\\dotfiles.py') set-theme $Name --no-windows
    if ($LASTEXITCODE -ne 0) {{ Write-Error 'set-theme no confirmo exito'; return }}
    $pf = @($PROFILE.CurrentUserAllHosts, $PROFILE) |
        Where-Object {{ $_ -and (Test-Path -LiteralPath $_) }} |
        Where-Object {{ @(Get-Content -LiteralPath $_ | Where-Object {{ $_.StartsWith('# >>> dotfiles-theme') }}).Count -gt 0 }} |
        Select-Object -First 1
    if (-not $pf) {{ Write-Warning 'no hay bloque dotfiles-theme en el perfil'; return }}
    $in = $false; $block = @()
    foreach ($l in @(Get-Content -LiteralPath $pf)) {{
        if ($l.StartsWith('# >>> dotfiles-theme')) {{ $in = $true; continue }}
        if ($in -and $l.StartsWith('# <<< dotfiles-theme')) {{ break }}
        if ($in) {{ $block += $l }}
    }}
    if ($block.Count) {{ . ([scriptblock]::Create(($block -join [Environment]::NewLine))) }}
}}"""
    lines = [
        f"# Paleta y utilidades del tema {tokens['THEME_NAME']}",
        f"$env:THEME_NAME = '{q(tokens['THEME_NAME'])}'",
        f"$env:THEME_ENV_FILE = '{q(tokens['__file'])}'",
        f"$env:THEME_BG = '{tokens['THEME_BG']}'",
        f"$env:THEME_FG = '{tokens['THEME_FG']}'",
        f"$env:THEME_GREEN = '{tokens['THEME_GREEN']}'",
        f"$env:THEME_ORANGE = '{tokens['THEME_ORANGE']}'",
        f"$env:THEME_YELLOW = '{tokens['THEME_YELLOW']}'",
        f"$env:THEME_PURPLE = '{tokens['THEME_PURPLE']}'",
        f"$env:THEME_COMMENT = '{tokens['THEME_COMMENT']}'",
        f"$env:BAT_THEME = '{q(tokens['THEME_BAT_THEME'])}'",
        f"$env:EZA_COLORS = '{q(tokens['THEME_EZA_COLORS'])}'",
        f"$env:EXA_COLORS = '{q(tokens['THEME_EZA_COLORS'])}'",
        f"$env:FZF_DEFAULT_OPTS = '{q(tokens['THEME_FZF_OPTS'])}'",
        "if (Get-Module -ListAvailable PSReadLine) {",
        "    try {",
        "        Set-PSReadLineOption -Colors @{",
        f"            Command   = '{tokens['THEME_GREEN']}'",
        f"            Parameter = '{tokens['THEME_ORANGE']}'",
        f"            String    = '{tokens['THEME_YELLOW']}'",
        f"            Comment   = '{tokens['THEME_COMMENT']}'",
        "        }",
        "    } catch { }",
        "}",
        "try { if (Get-Module -ListAvailable Terminal-Icons) { Import-Module Terminal-Icons -ErrorAction Stop } } catch { }",
        set_theme_fn,
    ]
    return "\n".join(lines)


def _ps_prompt(tokens: dict[str, str]) -> bool:
    name = tokens.get("THEME_OMP_THEME", "")
    if not name or not SAFE_NAME.match(name):
        warn(f"THEME_OMP_THEME invalido ('{name}'); no se toca el prompt")
        return True
    src = PATHS.repo / "config" / "oh-my-posh" / f"{name}.omp.json"
    directory = PATHS.project / "themes" / "oh-my-posh"
    dst = directory / f"{name}.omp.json"
    if src.is_file():
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    elif not dst.is_file():
        warn(f"tema de prompt '{name}' no esta en el repo ni instalado; se deja el actual")
        return True
    body = "\n".join(
        [
            f"$poshConfig = '{str(dst).replace(chr(39), chr(39) * 2)}'",
            "if (Get-Command oh-my-posh -ErrorAction SilentlyContinue) {",
            "    oh-my-posh init pwsh --config $poshConfig | Invoke-Expression",
            "    if ($env:THEME_GREEN) { try { Set-PSReadLineOption -Colors @{ Command = $env:THEME_GREEN; Parameter = $env:THEME_ORANGE; String = $env:THEME_YELLOW; Comment = $env:THEME_COMMENT } } catch { } }",
            "}",
        ]
    )
    return _ps_profile_block(
        "# >>> dotfiles-oh-my-posh (no editar)", "# <<< dotfiles-oh-my-posh", body
    )


def _jsonc_strip(text: str) -> str:
    """Quita comentarios // y /* */ fuera de cadenas (settings.json admite JSONC)."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = escape = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def terminal_settings() -> Path | None:
    local = PATHS.localappdata
    candidates: list[Path] = []
    packages = local / "Packages"
    if packages.is_dir():
        for item in sorted(packages.glob("Microsoft.WindowsTerminal*/LocalState/settings.json")):
            candidates.append(item)
    candidates.append(local / "Microsoft" / "Windows Terminal" / "settings.json")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else None


def _wt_scheme(tokens: dict[str, str]) -> dict:
    fragment = PATHS.repo / "config" / "windows-terminal" / f"{tokens['THEME_NAME']}.json"
    if not fragment.is_file():
        fragment = PATHS.repo / "config" / "windows-terminal" / "dracula.json"
    data = common.read_json(fragment)
    return {k: v for k, v in data.items() if not k.startswith("$")}


def _terminal(tokens: dict[str, str], dry_run: bool = False) -> bool:
    settings = terminal_settings()
    if not settings or not settings.is_file():
        log("Windows Terminal no esta instalado o no hay settings.json")
        return False
    try:
        data = json.loads(_jsonc_strip(settings.read_text(encoding="utf-8")))
    except ValueError:
        warn(f"no se pudo analizar {settings}; aplica manualmente el fragmento de config/windows-terminal")
        return False
    scheme = _wt_scheme(tokens)
    if not all(scheme.get(k) for k in ("name", "background", "foreground", "black", "white")):
        warn(f"el esquema {tokens['THEME_NAME']} esta incompleto; se deja settings.json sin tocar")
        return False
    if dry_run:
        log(f"dry-run: se escribira {settings}")
        return True
    schemes = [s for s in data.get("schemes", []) if s.get("name") != scheme["name"]]
    schemes.append(scheme)
    data["schemes"] = schemes
    profiles = data.setdefault("profiles", {})
    defaults = profiles.setdefault("defaults", {})
    defaults["colorScheme"] = scheme["name"]
    defaults["font"] = {"face": tokens["THEME_FONT_FAMILY"], "size": float(tokens["THEME_FONT_SIZE"])}
    defaults["useAcrylic"] = tokens["THEME_WT_ACRYLIC"].lower() == "true"
    opacity = tokens["THEME_WT_OPACITY"]
    if opacity.isdigit() and 0 <= int(opacity) <= 100:
        defaults["opacity"] = int(opacity)
    _backup(settings)
    common.atomic_write(settings, json.dumps(data, ensure_ascii=False, indent=4) + "\n", common.file_mode(settings))
    log(f"Windows Terminal: esquema {scheme['name']} y fuente {tokens['THEME_FONT_FAMILY']} aplicados")
    return True


def apply_windows(tokens: dict[str, str]) -> dict[str, str]:
    layers: dict[str, str] = {}
    if _ps_profile_block("# >>> dotfiles-theme (no editar)", "# <<< dotfiles-theme", _ps_theme_body(tokens)):
        layers["shell"] = str(_ps_profiles()[0])
        log("Paleta aplicada al perfil de PowerShell")
    else:
        warn("perfiles sin bloque de tema (o bloque incompleto)")
    if not _ps_prompt(tokens):
        warn("perfiles sin bloque de oh-my-posh")
    for name, fn in (
        ("alacritty", _alacritty),
        ("git", _git),
        ("lazygit", _lazygit),
        ("herdr", _herdr),
        ("nvim", _nvim),
        ("opencode", _opencode),
    ):
        result = fn(tokens)
        if result:
            layers[name] = result
    _terminal(tokens)
    return layers


# ------------------------------------------------------------ entorno Windows


def windows_user_dir() -> Path | None:
    """Carpeta C:\\Users\\<usuario> vista desde WSL (solo si existe y es escribible)."""
    if not PATHS.is_wsl or os.environ.get("DOTFILES_HOME"):
        return None
    if os.environ.get("DOTFILES_SET_THEME_NO_WINDOWS") == "1":
        return None
    override = os.environ.get("THEME_WINDOWS_USER_DIR")
    if override:
        path = Path(override)
        return path if path.is_dir() else None
    base = Path("/mnt/c/Users")
    if not base.is_dir():
        return None
    found: Path | None = None
    for entry in sorted(base.iterdir()):
        if entry.name in {"Public", "Default", "Default User", "All Users", "Desktop"}:
            continue
        if entry.name.startswith("TEMP") or not (entry / ".config").is_dir():
            continue
        found = entry
        if entry.name == os.environ.get("USER"):
            break
    if found is None or not os.access(found, os.W_OK):
        return None
    return found


def _py_exe() -> str:
    return os.environ.get("DOTFILES_PY") or ("python" if PATHS.is_windows else "python3")


# ------------------------------------------------------------------- fuente


def _font_installed() -> bool:
    family = DEFAULTS["THEME_FONT_FAMILY"]
    if PATHS.is_windows:
        if not PATHS.font_dir.is_dir():
            return False
        return any("JetBrainsMono" in p.name for p in PATHS.font_dir.iterdir())
    if not common.have("fc-match"):
        return False
    _, out = common.run_capture(["fc-match", family])
    return family.lower() in out.lower()


def _font_files() -> list[Path]:
    if not PATHS.font_dir.is_dir():
        return []
    patterns = ("JetBrainsMono*NerdFont*.ttf", "JetBrainsMono*NerdFont*.otf")
    return [p for pattern in patterns for p in PATHS.font_dir.glob(pattern)]


def _font_refresh() -> None:
    if PATHS.is_windows:
        _register_windows_fonts()
        return
    if common.have("fc-cache"):
        common.run(["fc-cache", "-f"], quiet=True)


def _register_windows_fonts() -> None:
    if not PATHS.is_windows:
        return
    try:
        import ctypes
        import winreg
    except ImportError:
        return
    gdi = ctypes.windll.gdi32
    key = winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows NT\CurrentVersion\Fonts",
        0,
        winreg.KEY_ALL_ACCESS,
    )
    try:
        for font in _font_files():
            gdi.AddFontResourceW(str(font))
            winreg.SetValueEx(key, f"{font.stem} (TrueType)", 0, winreg.REG_SZ, str(font))
    except OSError:
        pass
    finally:
        winreg.CloseKey(key)
    try:
        ctypes.windll.user32.SendMessageW(0xFFFF, 0x001D, 0, 0)  # WM_FONTCHANGE
    except OSError:
        pass


def ensure_font(tokens: dict[str, str] | None = None) -> bool:
    tokens = tokens or load()[0]
    family = tokens["THEME_FONT_FAMILY"]
    if _font_installed():
        log(f"Fuente {family} ya instalada")
        return True
    if _font_files():
        _font_refresh()
        if _font_installed() or PATHS.is_windows:
            log(f"Fuente {family} visible tras refrescar la cache")
            return True
    url = f"{tokens['THEME_NERD_REPO_URL']}/releases/download/{tokens['THEME_NERD_VERSION']}/{tokens['THEME_NERD_ASSET']}"
    log(f"Descargando {url}")
    PATHS.font_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dotfiles-font-") as tmp:
        archive = Path(tmp) / "font.zip"
        try:
            common.download(url, archive)
            common.extract_zip(archive, Path(tmp) / "x")
        except (OSError, RuntimeError) as exc:
            warn(f"No se pudo descargar la fuente desde {url}: {exc}")
            return False
        root = Path(tmp) / "x"
        count = 0
        for item in root.rglob("*"):
            if item.is_file() and item.suffix.lower() in {".ttf", ".otf"} and "__MACOSX" not in item.parts:
                shutil.copy2(item, PATHS.font_dir / item.name)
                count += 1
    log(f"{count} archivos de fuente extraidos en {PATHS.font_dir}")
    _font_refresh()
    if _font_installed():
        log(f"Fuente {family} instalada ({tokens['THEME_NERD_VERSION']})")
        return True
    if _font_files():
        warn(f"TTFs instalados en {PATHS.font_dir} pero fontconfig aun no los ve; se indexaran al reiniciar")
        return True
    warn(f"La fuente no es visible; revisa {PATHS.font_dir}")
    return False


# --------------------------------------------------------------------- apply


def apply(mode: str = "all", tokens: dict[str, str] | None = None) -> int:
    if tokens is None:
        try:
            tokens, _ = load()
        except RuntimeError as exc:
            warn(str(exc))
            return 1
    if PATHS.is_windows:
        layers = apply_windows(tokens)
        if mode == "all":
            write_manifest(tokens, layers)
        log(f"Tema {tokens['THEME_NAME']} aplicado (fuente {tokens['THEME_FONT_FAMILY']})")
        return 0

    layers: dict[str, str] = {}
    result = _alacritty(tokens)
    if result:
        layers["alacritty"] = result
    if mode == "alacritty":
        return 0
    for name, fn in (
        ("shell", _shell),
        ("git", _git),
        ("lazygit", _lazygit),
        ("herdr", _herdr),
        ("nvim", _nvim),
        ("tmux", _tmux),
        ("fastfetch", lambda t: _layer("fastfetch", PATHS.home / ".config" / "fastfetch",
                                       "config/fastfetch/config.jsonc.tpl",
                                       PATHS.home / ".config" / "fastfetch" / "config.jsonc", t)),
        ("yazi", lambda t: _layer("yazi", PATHS.home / ".config" / "yazi",
                                  "config/yazi/theme.toml.tpl",
                                  PATHS.home / ".config" / "yazi" / "theme.toml", t)),
        ("btop", _btop),
        ("opencode", _opencode),
    ):
        try:
            value = fn(tokens)
        except (OSError, RuntimeError) as exc:
            warn(f"{name}: {exc}")
            continue
        if value:
            layers[name] = value
    write_manifest(tokens, layers)
    _mirror_windows(tokens, layers)
    log(f"Tema {tokens['THEME_NAME']} aplicado (fuente {tokens['THEME_FONT_FAMILY']})")
    return 0


def _mirror_windows(tokens: dict[str, str], layers: dict[str, str]) -> None:
    """Copia capas de datos a la cuenta Windows cuando corremos en WSL."""
    target = windows_user_dir()
    if not target:
        return
    theme_dir = target / ".config" / "enviroment-dotfiles" / "theme"
    try:
        theme_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tokens["__file"], theme_dir / Path(tokens["__file"]).name)
    except OSError:
        warn("Windows: no se pudo copiar el .env del tema")
        return
    data = {
        "theme": tokens["THEME_NAME"],
        "font": tokens["THEME_FONT_FAMILY"],
        "nerd_version": tokens["THEME_NERD_VERSION"],
        "applied": common_now(),
        "env_file": str(theme_dir / Path(tokens["__file"]).name),
    }
    if layers:
        data["layers"] = layers
    try:
        common.atomic_write(
            target / ".config" / "enviroment-dotfiles" / "theme.json",
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            0o644,
        )
    except OSError:
        pass
    log(f"Windows: tema {tokens['THEME_NAME']} copiado a {theme_dir}")


# ------------------------------------------------------------------- listado


def list_themes() -> int:
    active = active_name()
    colour = not (os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb")

    def swatch(hex_colour: str) -> str:
        value = hex_colour.lstrip("#")
        if len(value) != 6:
            return ""
        return f"\033[48;2;{int(value[0:2], 16)};{int(value[2:4], 16)};{int(value[4:6], 16)}m  \033[0m"

    for name in available_names():
        path = env_file(PATHS.theme_src / f"{name}.env")
        if not path:
            continue
        values = _parse_env(path)
        if not colour:
            print(f"{name} (activo)" if name == active else name)
            continue
        line = name + (" (activo)" if name == active else "") + " "
        line += swatch(values.get("THEME_BG", "")) + swatch(values.get("THEME_FG", ""))
        for key in ("THEME_GREEN", "THEME_YELLOW", "THEME_PINK", "THEME_CYAN"):
            line += swatch(values.get(key, ""))
        print(f"{line}  {values.get('THEME_BG', '')}/{values.get('THEME_FG', '')}")
    return 0


# ------------------------------------------------------------------ set-theme


def _bashrc_theme_line(name: str, env: Path) -> None:
    rc = PATHS.home / ".bashrc"
    line = f'export THEME_ENV_FILE="{env}"'
    text = rc.read_text(encoding="utf-8", errors="surrogateescape") if rc.is_file() else ""
    lines = text.splitlines()
    replaced = False
    for i, current in enumerate(lines):
        if current.startswith("export THEME_ENV_FILE="):
            lines[i] = line
            replaced = True
    if not replaced:
        for i, current in enumerate(lines):
            if current.startswith("# >>> dotfiles-theme (apply-theme"):
                lines.insert(i + 1, line)
                replaced = True
                break
    if not replaced:
        lines.append(line)
    _backup(rc)
    common.atomic_write(rc, "\n".join(lines) + "\n", common.file_mode(rc, 0o644))


def _reload_live(no_reload: bool) -> tuple[str, str]:
    if no_reload:
        return "omitida (--no-reload)", "omitida (--no-reload)"
    conf = PATHS.home / ".config" / "tmux" / "dotfiles-theme.conf"
    if not common.have("tmux"):
        tmux = "tmux no instalado"
    else:
        rc, _ = common.run_capture(["tmux", "ls"])
        if rc != 0:
            tmux = "sin servidor tmux corriendo"
        elif conf.is_file() and common.run(["tmux", "source-file", str(conf)]).returncode == 0:
            common.run(["tmux", "refresh-client", "-S"])
            tmux = "recargado (tmux source-file)"
        else:
            tmux = f"fallo; a mano: tmux source-file {conf}"
    if not common.have("herdr"):
        herdr = "herdr no instalado"
    else:
        rc, _ = common.run_capture(["herdr", "status", "server"])
        if rc != 0:
            herdr = "sin servidor herdr corriendo"
        elif common.run(["herdr", "server", "reload-config"]).returncode == 0:
            herdr = "recargado (herdr server reload-config)"
        else:
            herdr = "fallo; a mano: herdr server reload-config"
    return tmux, herdr


def set_theme(name: str, dry_run: bool = False, no_reload: bool = False) -> int:
    if not valid_name(name):
        warn(f"tema {name} no existe. Disponibles: {', '.join(available_names())}")
        return 1
    env = PATHS.theme_src / f"{name}.env"
    if not env.is_file():
        env = PATHS.project / "theme" / f"{name}.env"
    if dry_run:
        print("dry-run (no se escribe nada):")
        print(f"  ~/.bashrc: export THEME_ENV_FILE=\"{env}\"")
        print(f"  capas: alacritty, bashrc, git, lazygit, herdr, nvim, tmux, fastfetch, yazi, btop, cli.json, manifiesto")
        print(f"  cli.json x{3 if PATHS.is_wsl else 2}: theme.name={name}")
        print("  recarga en vivo (salvo --no-reload): tmux source-file + herdr reload-config")
        if os.environ.get("DOTFILES_SET_THEME_NO_WINDOWS") == "1":
            print("  Windows: omitido (--no-windows)")
        return 0
    tokens, path = load(name)
    tokens["__file"] = str(env)
    if not PATHS.is_windows:
        _bashrc_theme_line(name, env)
        log(f"~/.bashrc: THEME_ENV_FILE -> {name}")
    if apply("all", tokens) != 0:
        warn("apply-theme termino con errores; las capas anteriores quedaron aplicadas")
    set_cli_theme(PATHS.repo / "config" / "opencode" / "cli.json", name)
    tmux, herdr = ("omitida", "omitida") if PATHS.is_windows else _reload_live(no_reload)
    print(
        f"\nTema '{name}' aplicado. Estado de las recargas:\n"
        f"  | bashrc (bat/eza/fzf/ls) | terminal nueva o 'source ~/.bashrc' |\n"
        f"  | tmux                     | {tmux} |\n"
        f"  | herdr                    | {herdr} |\n"
        "  | git delta/diff, Windows Terminal | inmediato si la app corre |\n"
        "  | Alacritty, lazygit, nvim, btop, yazi, opencode | reiniciar la app |"
    )
    return 0
