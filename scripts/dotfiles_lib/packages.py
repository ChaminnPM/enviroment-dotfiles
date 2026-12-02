"""Paquetes, herramientas y persistencia de entorno.

Sustituye a bootstrap.sh/bootstrap.ps1 en lo que no es tema ni identidad:
dependencias base, paquetes custom, Node, OpenCode, herdr, oh-my-bash y los
bloques de arranque de shell. Todo se ejecuta como argv (nunca una cadena de
shell) y degrada a aviso: un paquete que falta no aborta la instalacion.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import common, theme
from .common import PATHS, log, warn

ENV_HEADER = "# >>> dotfiles-env (no editar)"
ENV_FOOTER = "# <<< dotfiles-env"
PROFILE_HEADER = "# >>> dotfiles-profile (no editar)"
PROFILE_FOOTER = "# <<< dotfiles-profile"
ZSH_HEADER = "# >>> dotfiles-zsh (no editar)"
ZSH_FOOTER = "# <<< dotfiles-zsh"
BASH_PROFILE_HEADER = "# >>> dotfiles-shell (no editar)"
BASH_PROFILE_FOOTER = "# <<< dotfiles-shell"

# Comandos que el instalador deja disponibles en una terminal nueva.
PATH_DIRS = ("~/.local/bin", "~/.opencode/bin", "~/.herdr/bin")

NVM_PIN = "v0.40.8"
FALLBACKS = {
    "fzf": ("fzf", "https://github.com/junegunn/fzf/releases/download/v0.65.0/fzf-0.65.0-linux_amd64.tar.gz", ""),
    "ripgrep": (
        "rg",
        "https://github.com/BurntSushi/ripgrep/releases/download/14.1.1/ripgrep-14.1.1-x86_64-unknown-linux-musl.tar.gz",
        "ripgrep-14.1.1-x86_64-unknown-linux-musl/rg",
    ),
    "bat": (
        "bat",
        "https://github.com/sharkdp/bat/releases/download/v0.25.0/bat-v0.25.0-x86_64-unknown-linux-musl.tar.gz",
        "bat-v0.25.0-x86_64-unknown-linux-musl/bat",
    ),
    "eza": ("eza", "https://github.com/eza-community/eza/releases/download/v0.23.0/eza_x86_64-unknown-linux-gnu.tar.gz", ""),
    "zoxide": (
        "zoxide",
        "https://github.com/ajeetdsouza/zoxide/releases/download/v0.9.8/zoxide-0.9.8-x86_64-unknown-linux-musl.tar.gz",
        "",
    ),
    "fd-find": ("fd", "https://github.com/sharkdp/fd/releases/download/v10.2.0/fd-v10.2.0-x86_64-unknown-linux-musl.tar.gz", "fd-v10.2.0-x86_64-unknown-linux-musl/fd"),
    "lazygit": (
        "lazygit",
        "https://github.com/jesseduffield/lazygit/releases/download/v0.55.0/lazygit_0.55.0_Linux_x86_64.tar.gz",
        "",
    ),
}


def _results() -> dict[str, str]:
    return common.read_results()


# --------------------------------------------------------------- dependencias


def _base_packages() -> list[str]:
    packages: list[str] = []
    for cmd, pkg in (
        ("git", "git"),
        ("curl", "curl"),
        ("tar", "tar"),
        ("ssh-keygen", "openssh-client"),
        ("cc", "build-essential"),
        ("gcc", "build-essential"),
    ):
        if not common.have(cmd) and pkg not in packages:
            packages.append(pkg)
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        for cmd, pkg in (("xdg-open", "xdg-utils"), ("wl-copy", "wl-clipboard"), ("xclip", "xclip")):
            if not common.have(cmd):
                packages.append(pkg)
    return packages


def _translate(packages: list[str]) -> list[str]:
    mgr = common.pkg_manager()
    if not mgr or mgr == "apt-get":
        return packages
    mapped: dict[tuple[str, str], list[str]] = {
        ("dnf", "openssh-client"): ["openssh-clients"],
        ("pacman", "openssh-client"): ["openssh"],
        ("dnf", "build-essential"): ["gcc", "gcc-c++", "make"],
        ("pacman", "build-essential"): ["base-devel"],
        ("zypper", "build-essential"): ["gcc", "gcc-c++", "make"],
        ("apk", "build-essential"): ["build-base"],
    }
    out: list[str] = []
    for pkg in packages:
        out.extend(mapped.get((mgr, pkg), [pkg]))
    return out


def deps() -> int:
    if PATHS.is_windows:
        return _windows_packages(("base", "apps"))
    names = _translate(_base_packages())
    if not names:
        log("Todas las dependencias base ya estaban instaladas")
    else:
        log(f"Instalando: {' '.join(names)}")
        common.pkg_install(names, timeout=int(os.environ.get("APT_TIMEOUT", "900")))
    if not common.have("git"):
        warn("git no esta disponible; instala git con tu gestor de paquetes")
        return 1
    log("Dependencias base listas")
    return 0


def custom() -> int:
    selected = (_results().get("extras") or os.environ.get("DOTFILES_EXTRAS") or "").split()
    if not selected:
        log("No se seleccionaron paquetes custom")
        return 0
    if PATHS.is_windows:
        return _windows_packages(("custom",), selected)
    missing: list[str] = []
    for pkg in selected:
        if pkg in ("lazyvim", "neovim"):
            continue
        if pkg == "fd-find":
            if not (common.have("fd") or common.have("fdfind")):
                missing.append(pkg)
        elif not common.have(pkg):
            missing.append(pkg)
    if missing:
        if not common.pkg_install(missing):
            # Sin sudo se intenta el binario user-space pinnado.
            for pkg in missing:
                spec = FALLBACKS.get(pkg)
                if not spec:
                    warn(f"instala manualmente: {pkg}")
                    continue
                name, url, inner = spec
                if common.install_user_bin(name, url, inner):
                    log(f"{pkg} instalado en {PATHS.local_bin}")
                else:
                    warn(f"No se pudo instalar {pkg}")
    if "neovim" in selected or "lazyvim" in selected:
        _ensure_nvim()
    if "lazyvim" in selected:
        _lazyvim_starter()
    log("Paquetes custom atendidos")
    return 0


def _ensure_nvim() -> bool:
    version = os.environ.get("NEOVIM_VERSION", "v0.11.4")
    current = common.which("nvim")
    if current and common.version_tuple(common.command_version(current)) > (0, 11, 2):
        log(f"neovim OK ({current})")
        return True
    arch = "arm64" if os.uname().machine in ("aarch64", "arm64") else "x86_64"
    for asset in (f"nvim-linux-{arch}", "nvim-linux64"):
        url = f"https://github.com/neovim/neovim/releases/download/{version}/{asset}.tar.gz"
        try:
            with tempfile.TemporaryDirectory(prefix="dotfiles-nvim-") as tmp:
                archive = Path(tmp) / "nvim.tar.gz"
                log(f"Descargando neovim ({version}, {asset})")
                common.download(url, archive)
                common.extract_tar_gz(archive, Path(tmp))
                target = PATHS.home / ".local" / "nvim"
                if target.exists():
                    backup = target.with_name(f"nvim.bak-{common.RUN_ID}")
                    shutil.move(str(target), str(backup))
                    log(f"Respaldo de neovim anterior: {backup}")
                shutil.move(str(Path(tmp) / asset), str(target))
        except (OSError, RuntimeError) as exc:
            warn(f"No se pudo instalar neovim desde {url}: {exc}")
            continue
        link = PATHS.local_bin / "nvim"
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(target / "bin" / "nvim")
        common.env_path_add(PATHS.local_bin)
        log(f"neovim instalado en {target}")
        return True
    warn(f"neovim quedo sin la version requerida (> 0.11.2)")
    return False


def _lazyvim_starter() -> None:
    destination = PATHS.home / ".config" / "nvim"
    if destination.is_dir():
        return
    log("Clonando LazyVim starter")
    result = common.run(
        ["git", "clone", "--depth", "1", "https://github.com/LazyVim/starter", str(destination)],
        timeout=300,
    )
    if result.returncode != 0:
        warn("No se pudo instalar LazyVim automaticamente")
        return
    common.rm(destination / ".git")


# ---------------------------------------------------------------------- Node


def _node_lts() -> str:
    import urllib.request

    try:
        request = urllib.request.Request("https://nodejs.org/dist/index.json", headers=common._HTTP_UA)
        with urllib.request.urlopen(request, timeout=60) as response:
            entries = json.load(response)
    except (OSError, ValueError):
        return os.environ.get("NODE_VERSION", "v22.20.0")
    for entry in entries:
        if entry.get("lts"):
            return str(entry["version"])
    return os.environ.get("NODE_VERSION", "v22.20.0")


def node() -> int:
    if common.have("node"):
        log(f"Node ya instalado ({common.command_version('node', ['--version'])})")
    else:
        version = os.environ.get("NODE_VERSION") or _node_lts()
        log(f"Instalando Node {version} en {PATHS.project / 'node'}")
        if not common.node_install(version):
            return 1
    bindir = Path(common.which("node") or "").parent
    if bindir.is_dir():
        common.env_path_add(bindir)
    if common.have("node"):
        log(f"Node {common.command_version('node', ['--version'])}")
    if not common.npm():
        warn("npm no esta disponible; 'Restaurar configuracion' no podra instalar dependencias")
    return 0


def nvm_update() -> int:
    """Actualiza nvm solo si ya existe; nvm es un repo git, no un instalador."""
    root = PATHS.home / ".nvm"
    if not (root / "nvm.sh").is_file():
        log("nvm no instalado; nada que actualizar")
        return 0
    current = ""
    if common.have("git"):
        current = common.run_capture(["git", "-C", str(root), "describe", "--tags", "--abbrev=0"])[1].strip()
    if not (root / ".git").is_dir():
        log(f"~/.nvm no es un clon git; no se toca (version {current or '?'})")
        return 0
    want = os.environ.get("NVM_VERSION", NVM_PIN)
    if current == want:
        log(f"nvm {current} ya esta en la version fijada")
        return 0
    log(f"Actualizando nvm {current or '?'} -> {want}")
    for argv in (
        ["git", "-C", str(root), "fetch", "--tags", "--depth", "1", "origin", want],
        ["git", "-C", str(root), "checkout", "--force", want],
    ):
        if common.run(argv, timeout=300).returncode != 0:
            warn(f"No se pudo actualizar nvm a {want}")
            return 1
    log(f"nvm actualizado a {want}")
    return 0


# ---------------------------------------------------------------- instaladores


def _opencode_latest() -> tuple[str, str]:
    import urllib.request

    request = urllib.request.Request(
        "https://opencode.ai/update/api/latest/cli/npm", headers=common._HTTP_UA
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    package = (data.get("metadata") or {}).get("package") or "@opencode/cli"
    return str(data["version"]), str(package)


def opencode() -> int:
    if PATHS.is_windows:
        if not common.have("opencode") and not common.npm_install_global("@opencode/cli"):
            return 1
    elif not common.have("opencode"):
        try:
            version, package = _opencode_latest()
        except (OSError, ValueError, KeyError) as exc:
            warn(f"No se pudo consultar la version de OpenCode: {exc}")
            return 1
        arch = "arm64" if os.uname().machine in ("aarch64", "arm64") else "x64"
        target = f"linux-{arch}"
        name = f"cli-{target}-{version}.tgz"
        url = f"https://registry.npmjs.org/{package}-{target}/-/{name}"
        destination = PATHS.home / ".opencode" / "bin"
        try:
            with tempfile.TemporaryDirectory(prefix="dotfiles-opencode-") as tmp:
                archive = Path(tmp) / name
                log(f"Descargando OpenCode {version} ({target})")
                common.download(url, archive)
                common.extract_tar_gz(archive, Path(tmp))
                binary = Path(tmp) / "package" / "bin" / "opencode"
                if not binary.is_file():
                    raise RuntimeError("el paquete de OpenCode no trae package/bin/opencode")
                destination.mkdir(parents=True, exist_ok=True)
                shutil.copy2(binary, destination / "opencode")
                os.chmod(destination / "opencode", 0o755)
        except (OSError, RuntimeError) as exc:
            warn(f"No se pudo instalar OpenCode: {exc}")
            return 1
    for directory in (PATHS.home / ".opencode" / "bin", PATHS.local_bin, PATHS.home / "bin"):
        if directory.is_dir():
            common.env_path_add(directory)
    if common.have("opencode"):
        log(f"OpenCode {common.command_version('opencode')}")
        return 0
    warn("OpenCode no encontrado; revisa ~/.opencode/bin y el PATH persistido")
    return 1


def _herdr_manifest() -> dict:
    import urllib.request

    request = urllib.request.Request("https://herdr.dev/latest.json", headers=common._HTTP_UA)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def herdr() -> int:
    if not common.have("herdr"):
        try:
            manifest = _herdr_manifest()
            target = (
                "windows-x86_64"
                if PATHS.is_windows
                else ("linux-aarch64" if os.uname().machine in ("aarch64", "arm64") else "linux-x86_64")
            )
            url = manifest["assets"][target]
            checksum = (manifest.get("sha256") or {}).get(target, "")
            log(f"Instalando herdr {manifest.get('version', '?')} ({target})")
            with tempfile.TemporaryDirectory(prefix="dotfiles-herdr-") as tmp:
                archive = Path(tmp) / ("herdr.zip" if url.endswith(".zip") else "herdr")
                common.download(url, archive, checksum or None)
                if url.endswith(".zip"):
                    common.extract_zip(archive, Path(tmp) / "x")
                    binary = common.find_file(Path(tmp) / "x", "herdr.exe")
                else:
                    binary = archive
                if not binary:
                    raise RuntimeError("el paquete de herdr no trae el binario")
                destination = PATHS.project / "bin" if PATHS.is_windows else PATHS.local_bin
                destination.mkdir(parents=True, exist_ok=True)
                shutil.copy2(binary, destination / binary.name)
                if not PATHS.is_windows:
                    os.chmod(destination / binary.name, 0o755)
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            warn(f"No se pudo instalar herdr: {exc}")
            return 1
    for directory in (PATHS.home / ".herdr" / "bin", PATHS.local_bin, PATHS.home / ".opencode" / "bin"):
        if directory.is_dir():
            common.env_path_add(directory)
    if common.have("herdr"):
        log(f"herdr {common.command_version('herdr')}")
        return 0
    warn("herdr no encontrado; revisa ~/.local/bin y el PATH persistido")
    return 1


def restore() -> int:
    source = PATHS.repo / "config" / "opencode"
    destination = PATHS.opencode
    destination.mkdir(parents=True, exist_ok=True)
    common.copy_tree(source, destination)
    package = destination / "package.json"
    npm = common.npm()
    if package.is_file() and npm:
        PATHS.log_dir.mkdir(parents=True, exist_ok=True)
        logfile = PATHS.log_dir / f"npm-install-{common.RUN_ID}.log"
        log("Instalando dependencias npm")
        result = common.run([npm, "install", "--no-audit", "--no-fund"], cwd=destination, timeout=900)
        if result.returncode != 0:
            log("Reintentando npm install (prefer-online)")
            result = common.run(
                [npm, "install", "--no-audit", "--no-fund", "--prefer-online"], cwd=destination, timeout=900
            )
        logfile.write_text((result.stdout or "") + (result.stderr or ""), encoding="utf-8")
        if result.returncode != 0:
            warn(f"npm install fallo; revisa {logfile}")
    elif package.is_file():
        warn(f"npm no disponible; no se instalaron las dependencias de {destination}")
    log("Configuracion restaurada")
    return 0


def graphify() -> int:
    source = PATHS.repo / "config" / "opencode" / "skills" / "graphify"
    if not source.is_dir():
        log("graphify no encontrado en el repo")
        return 0
    destination = PATHS.opencode / "skills" / "graphify"
    destination.mkdir(parents=True, exist_ok=True)
    common.copy_tree(source, destination)
    log("graphify instalado")
    return 0


def oh_my_bash() -> int:
    if PATHS.is_windows:
        log("Windows no usa oh-my-bash (oh-my-posh se instala como app)")
        return 0
    tokens, _ = theme.load()
    name = tokens.get("THEME_OMB_THEME") or "vscode"
    if not theme.SAFE_NAME.match(name):
        warn(f"THEME_OMB_THEME invalido ('{name}'); se usa vscode")
        name = "vscode"
    root = PATHS.home / ".oh-my-bash"
    if not root.is_dir():
        log("Clonando oh-my-bash")
        result = common.run(
            ["git", "clone", "--depth", "1", "https://github.com/ohmybash/oh-my-bash.git", str(root)],
            timeout=300,
        )
        if result.returncode != 0:
            warn("Fallo el clonado de oh-my-bash")
            return 1
    body = "\n".join(
        [
            'export OSH="$HOME/.oh-my-bash"',
            f'OSH_THEME="{name}"',
            'source "$OSH/oh-my-bash.sh"',
        ]
    )
    rc = PATHS.home / ".bashrc"
    if not rc.exists():
        rc.touch()
    if not common.managed_block(rc, "# >>> dotfiles-oh-my-bash (no editar)", "# <<< dotfiles-oh-my-bash", body):
        warn("~/.bashrc tiene un bloque de oh-my-bash incompleto; no se modifico")
        return 1
    _aliases()
    log(f"oh-my-bash listo (tema {name})")
    return 0


def _aliases() -> None:
    source = PATHS.repo / "config" / "bash" / "bash_aliases"
    if not source.is_file():
        return
    destination = PATHS.home / ".bash_aliases"
    if destination.exists() and not destination.is_symlink():
        warn("~/.bash_aliases es un archivo propio; no se modifico")
        return
    if destination.is_symlink():
        current = Path(os.path.realpath(destination))
        if current != source:
            warn(f"~/.bash_aliases apunta a {current}; no se modifico")
            return
    if destination.is_symlink() or destination.exists():
        destination.unlink()
    destination.symlink_to(source)


# ------------------------------------------------------------------ wrappers

SYNC_WRAPPER = '''#!/usr/bin/env python3
"""sync-dotfiles: ejecuta scripts/dotfiles.py del checkout; si falta, clona."""
import os
import subprocess
import sys
import tempfile

REPO = {repo!r}
URL = os.environ.get("SYNC_REPO_URL", "https://github.com/ChaminnPM/enviroment-dotfiles.git")
REF = {ref!r}
SHA = {sha!r}
script = os.path.join(REPO, "scripts", "dotfiles.py")
if not os.path.isfile(script):
    tmp = tempfile.mkdtemp(prefix="sync-dotfiles-")
    clone = ["git", "clone", "--depth", "1"]
    if REF and REF != "main":
        clone += ["--branch", REF]
    if subprocess.run(clone + [URL, tmp]).returncode != 0:
        sys.exit("No se pudo clonar el repo para sync-dotfiles")
    if SHA:
        head = subprocess.run(["git", "-C", tmp, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head != SHA:
            sys.exit(f"HEAD del repo no coincide con SYNC_SHA ({{head}} != {{SHA}})")
    script = os.path.join(tmp, "scripts", "dotfiles.py")
sys.exit(subprocess.run([sys.executable, script, "sync", *sys.argv[1:]]).returncode)
'''

SET_THEME_WRAPPER = '''#!/usr/bin/env python3
"""set-theme: delega en scripts/dotfiles.py del checkout."""
import os
import subprocess
import sys

script = os.path.join({repo!r}, "scripts", "dotfiles.py")
sys.exit(subprocess.run([sys.executable, script, "set-theme", *sys.argv[1:]]).returncode)
'''


def wrappers() -> int:
    PATHS.local_bin.mkdir(parents=True, exist_ok=True)
    common.env_path_add(PATHS.local_bin)
    if PATHS.is_windows:
        log("Windows: set-theme se define en el perfil de PowerShell")
        return 0
    ref = os.environ.get("SYNC_REF", "")
    sha = os.environ.get("SYNC_SHA", "")
    if ref and not re.fullmatch(r"[A-Za-z0-9._/-]+", ref):
        warn("SYNC_REF invalido; se ignora")
        ref = ""
    if sha and not re.fullmatch(r"[0-9a-fA-F]{7,40}", sha):
        warn("SYNC_SHA invalido; se ignora")
        sha = ""
    for name, text in (
        ("sync-dotfiles", SYNC_WRAPPER.format(repo=str(PATHS.repo), ref=ref, sha=sha)),
        ("set-theme", SET_THEME_WRAPPER.format(repo=str(PATHS.repo))),
    ):
        target = PATHS.local_bin / name
        common.atomic_write(target, text, 0o755)
        os.chmod(target, 0o755)
    log("sync-dotfiles y set-theme instalados")
    return 0


# -------------------------------------------------------------- persistencia


def _ensure(path: Path) -> None:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        if not common.IS_WINDOWS:
            os.chmod(path, 0o644)


def _env_file() -> Path:
    envfile = PATHS.env_file
    if not envfile.is_file():
        envfile.parent.mkdir(parents=True, exist_ok=True)
        envfile.touch(mode=0o600)
    return envfile


def persist() -> int:
    if PATHS.is_windows:
        return _persist_windows()
    envfile = _env_file()
    quoted = common.shlex_quote(str(envfile))
    rc = PATHS.home / ".bashrc"
    _ensure(rc)
    if not common.managed_block(rc, ENV_HEADER, ENV_FOOTER, f"[ -f {quoted} ] && . {quoted}"):
        warn("No se pudo persistir el PATH en ~/.bashrc")
        return 1
    log("PATH persistido en ~/.bashrc")

    profile = PATHS.home / ".profile"
    _ensure(profile)
    body = "\n".join(
        [
            '[ -n "$BASH_VERSION" ] && [ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"',
            f"[ -f {quoted} ] && . {quoted}",
        ]
    )
    if not common.managed_block(profile, PROFILE_HEADER, PROFILE_FOOTER, body):
        warn("No se pudo configurar ~/.profile")
        return 1

    if common.have("zsh") or (PATHS.home / ".zshrc").exists():
        zsh = PATHS.home / ".zshrc"
        _ensure(zsh)
        body = "\n".join(
            [
                f"[ -f {quoted} ] && . {quoted}",
                'export NVM_DIR="$HOME/.nvm"',
                '[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"',
            ]
        )
        if not common.managed_block(zsh, ZSH_HEADER, ZSH_FOOTER, body):
            warn("No se pudo configurar ~/.zshrc")
            return 1

    shell_profile = PATHS.home / ".bash_profile"
    _ensure(shell_profile)
    body = "\n".join(
        [
            f"[ -f {quoted} ] && . {quoted}",
            '[ -f "$HOME/.bashrc" ] && source "$HOME/.bashrc"',
        ]
    )
    if not common.managed_block(shell_profile, BASH_PROFILE_HEADER, BASH_PROFILE_FOOTER, body):
        warn("No se pudo configurar ~/.bash_profile")
        return 1
    log("Entorno cargado automaticamente en shells nuevas")

    passfile = PATHS.state_dir / "sudo-pass"
    passfile.unlink(missing_ok=True)
    return 0


def _persist_windows() -> int:
    """En Windows el PATH vive en el registro; los perfiles los escribe el tema."""
    for directory in (PATHS.local_bin, PATHS.opencode / "bin", PATHS.project / "bin"):
        if directory.is_dir():
            common.env_path_add(directory)
    _execution_policy()
    log("PATH de usuario persistido en el registro")
    passfile = PATHS.state_dir / "sudo-pass"
    passfile.unlink(missing_ok=True)
    return 0


def _execution_policy() -> None:
    """RemoteSigned en CurrentUser si estaba Restricted (el perfil generado debe cargar)."""
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\PowerShell\1\ShellIds\Microsoft.PowerShell",
            0,
            winreg.KEY_ALL_ACCESS,
        )
    except OSError:
        return
    try:
        try:
            current = str(winreg.QueryValueEx(key, "ExecutionPolicy")[0])
        except FileNotFoundError:
            current = "Restricted"
        if current in ("Restricted", "Undefined", ""):
            winreg.SetValueEx(key, "ExecutionPolicy", 0, winreg.REG_SZ, "RemoteSigned")
            log("ExecutionPolicy CurrentUser -> RemoteSigned")
    except OSError:
        pass
    finally:
        winreg.CloseKey(key)


# -------------------------------------------------------- paquetes en Windows


def _packages_manifest() -> dict:
    try:
        return common.read_json(PATHS.repo / "config" / "windows" / "packages.json")
    except (OSError, ValueError) as exc:
        warn(f"No se pudo leer config/windows/packages.json: {exc}")
        return {}


def _windows_packages(keys: tuple[str, ...], selected: list[str] | None = None) -> int:
    manifest = _packages_manifest()
    entries = [entry for key in keys for entry in manifest.get(key, [])]
    if selected is not None:
        wanted = set(selected)
        entries = [entry for entry in entries if entry.get("key") in wanted]
    failed = 0
    for entry in entries:
        method = entry.get("method", "winget")
        command = entry.get("command", entry.get("key", ""))
        if command and common.have(command):
            continue
        if entry.get("scope") == "config":
            continue
        if method == "npm":
            if not common.npm_install_global(str(entry.get("package", ""))):
                warn(f"No se pudo instalar {entry.get('key')} con npm")
                failed += 1
            continue
        if method == "winget" and entry.get("id") and common.have("winget"):
            argv = [
                "winget",
                "install",
                "--id",
                str(entry["id"]),
                "--exact",
                "--silent",
                "--accept-package-agreements",
                "--accept-source-agreements",
                "--disable-interactivity",
            ]
            if entry.get("scope") in ("user", "system"):
                argv += ["--scope", str(entry["scope"])]
            log(f"winget install {entry['id']}")
            if common.run(argv, timeout=900).returncode == 0:
                continue
        fallback = entry.get("fallback") or {}
        if fallback.get("url"):
            url = os.environ.get(fallback.get("env", ""), fallback["url"]) if fallback.get("env") else fallback["url"]
            if common.install_user_bin(
                fallback.get("name", entry.get("key", "")), url, fallback.get("inner", ""), fallback.get("exe", "")
            ):
                continue
        warn(f"No se pudo instalar {entry.get('key')} (sin winget ni fallback usable)")
        failed += 1
    if keys == ("base", "apps"):
        _windows_python_shim()
    return 0 if failed == 0 else 1


def _windows_python_shim() -> None:
    shim = PATHS.project / "bin" / "python3.cmd"
    if not PATHS.project.joinpath("bin").is_dir():
        return
    if not shim.is_file():
        shim.write_bytes(b"@echo off\r\npython %*\r\n")
    common.env_path_add(shim.parent)


# ------------------------------------------------------------------ verificacion


def check_binary(label: str, binary: str) -> bool:
    found = common.which(binary)
    if found:
        log(f"{label} OK ({found})")
        return True
    warn(f"{label} no encontrado en PATH")
    return False
