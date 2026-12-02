"""Utilidades compartidas: rutas, mensajes, archivos y procesos.

Reglas:
  - nunca se construye una cadena de shell con datos del usuario;
  - toda escritura que puede pisar configuracion pasa por backup + tmp/rename;
  - los permisos se fijan donde el SO los soporta.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

IS_WINDOWS = os.name == "nt"
PANEL = bool(os.environ.get("NUI_STEP_RESULT") or os.environ.get("NUI_STATE_DIR"))
RUN_ID = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
_HTTP_UA = {"User-Agent": "enviroment-dotfiles-installer"}


# --------------------------------------------------------------------- rutas


def _platform() -> str:
    if IS_WINDOWS:
        return "windows"
    try:
        if "microsoft" in Path("/proc/sys/kernel/osrelease").read_text(errors="ignore").lower():
            return "wsl"
    except OSError:
        pass
    return "linux"


@dataclass
class Paths:
    platform: str = field(default_factory=_platform)
    home: Path = field(default_factory=lambda: Path(os.environ.get("DOTFILES_HOME") or Path.home()))
    repo: Path = field(
        default_factory=lambda: Path(os.environ.get("REPO_DIR") or Path(__file__).resolve().parents[2])
    )

    def __post_init__(self) -> None:
        h = self.home
        self.config = h / ".config"
        self.opencode = Path(os.environ.get("OPENCODE_DIR") or self.config / "opencode")
        self.project = self.config / "enviroment-dotfiles"
        self.bin_dir = self.project / "bin"
        self.log_dir = Path(os.environ.get("LOG_DIR") or self.project / "logs")
        self.state_dir = Path(os.environ.get("NUI_STATE_DIR") or self.project / "state")
        self.backup_dir = self.project / "backups"
        self.theme_dir = self.project / "theme"
        self.env_file = Path(os.environ.get("NUI_ENV_FILE") or self.project / ("env.ps1" if IS_WINDOWS else "env.sh"))
        self.manifest = self.project / "theme.json"
        self.accounts = self.project / "git-accounts.json"
        self.ssh_dir = h / ".ssh"
        self.gitconfig = h / ".gitconfig"
        self.local_bin = h / ".local" / "bin"
        self.font_dir = (
            h / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts"
            if IS_WINDOWS
            else h / ".local" / "share" / "fonts"
        )
        self.localappdata = Path(
            os.environ.get("DOTFILES_LOCALAPPDATA")
            or os.environ.get("LOCALAPPDATA")
            or h / "AppData" / "Local"
        )
        self.appdata = Path(
            os.environ.get("DOTFILES_APPDATA") or os.environ.get("APPDATA") or h / "AppData" / "Roaming"
        )
        self.documents = Path(os.environ.get("DOTFILES_DOCUMENTS") or h / "Documents")

    @property
    def theme_src(self) -> Path:
        return self.repo / "config" / "theme"

    @property
    def is_windows(self) -> bool:
        return self.platform == "windows"

    @property
    def is_wsl(self) -> bool:
        return self.platform == "wsl"


PATHS = Paths()




# ------------------------------------------------------------------ mensajes


def log(msg: str) -> None:
    if PANEL:
        print(f"##log {msg}", flush=True)
    else:
        print(msg, flush=True)


def warn(msg: str) -> None:
    if PANEL:
        print(f"##warn {msg}", flush=True)
    else:
        print(f"[WARN] {msg}", file=sys.stderr, flush=True)


def progress(pct: int) -> None:
    if PANEL:
        print(f"##progress {max(0, min(100, int(pct)))}", flush=True)


def title(msg: str) -> None:
    if PANEL:
        print(f"##title {msg}", flush=True)


def die(msg: str, code: int = 1) -> "NoReturn":  # type: ignore[name-defined]
    warn(msg)
    raise SystemExit(code)


# --------------------------------------------------------------- formularios


def read_results() -> dict[str, str]:
    """Lee el archivo NUI_STEP_RESULT (pares clave='valor', admite multilinea)."""
    path = os.environ.get("NUI_STEP_RESULT")
    if not path or not Path(path).is_file():
        return {}
    import shlex

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    values: dict[str, str] = {}
    for token in shlex.split(text, comments=True):
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        values[key.strip()] = value
    return values


def confirm(ident: str, question: str, timeout: int = 600) -> bool:
    """Pregunta al usuario: input en consola, ##confirm en el panel."""
    if not PANEL:
        try:
            answer = input(f"{question} [s/N] ").strip().lower()
        except EOFError:
            return False
        return answer in {"s", "si", "sí", "y", "yes"}
    if not os.environ.get("NUI_PANEL"):
        # Runner de texto o nui sin ##confirm: no hay quien responda.
        log(f"{question} (sin panel interactivo: no)")
        return False
    print(f"##confirm {ident} {question}", flush=True)
    state = Path(os.environ.get("NUI_STATE_DIR", ""))
    if not state.is_dir():
        return False
    target = state / f"confirm-{ident}.env"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if target.is_file():
            text = target.read_text(encoding="utf-8", errors="ignore")
            target.unlink(missing_ok=True)
            return "=true" in text.lower()
        time.sleep(0.2)
    warn(f"Sin respuesta a '{question}'; el paso continua")
    return False


# ------------------------------------------------------------------- archivos


def file_mode(path: Path, default: int = 0o644) -> int:
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return default


def backup(path: Path) -> Path | None:
    """Copia path a backups/ una sola vez por ejecucion."""
    if not path.exists():
        return None
    try:
        PATHS.backup_dir.mkdir(parents=True, exist_ok=True)
        if not IS_WINDOWS:
            os.chmod(PATHS.backup_dir, 0o700)
    except OSError:
        return None
    marker = Path(tempfile.gettempdir()) / f"dotfiles-backup-{RUN_ID}-{_safe_key(str(path))}"
    if marker.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = PATHS.backup_dir / f"{path.name}.{stamp}"
    n = 1
    while dest.exists():
        dest = PATHS.backup_dir / f"{path.name}.{stamp}.{n}"
        n += 1
    try:
        if path.is_dir():
            shutil.copytree(path, dest, symlinks=True)
        else:
            shutil.copy2(path, dest)
        marker.write_text("", encoding="utf-8")
    except OSError as exc:
        warn(f"No se pudo respaldar {path}: {exc}")
        return None
    log(f"Respaldo creado: {dest}")
    return dest


def _safe_key(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)


def atomic_write(path: Path, content: str | bytes, mode: int | None = None, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode(encoding) if isinstance(content, str) else content
    tmp = path.with_name(path.name + ".dotfiles.tmp")
    tmp.write_bytes(data)
    if mode is not None and not IS_WINDOWS:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def managed_block(
    path: Path,
    header: str,
    footer: str,
    body: str,
    position: str = "append",
    mode: int | None = None,
) -> bool:
    """Inserta/actualiza un bloque delimitado sin tocar el resto del archivo."""
    if path.exists():
        text = path.read_text(encoding="utf-8", errors="surrogateescape")
        lines = text.splitlines()
        if header in lines and footer not in lines:
            warn(f"Bloque incompleto en {path} (falta {footer!r}); no se modifica")
            return False
        kept: list[str] = []
        inside = False
        for line in lines:
            if line == header:
                inside = True
                continue
            if line == footer:
                inside = False
                continue
            if not inside:
                kept.append(line)
        rest = "\n".join(kept)
        if rest and not rest.endswith("\n"):
            rest += "\n"
    else:
        rest = ""
    block = f"{header}\n{body.rstrip()}\n{footer}\n"
    content = block + rest if position == "prepend" else rest + block
    backup(path)
    atomic_write(path, content, mode if mode is not None else file_mode(path))
    return True


def write_managed(path: Path, header: str, footer: str, body: str, position: str = "append") -> bool:
    return managed_block(path, header, footer, body, position)


def block_body(path: Path, header: str, footer: str) -> str:
    if not path.is_file():
        return ""
    out: list[str] = []
    inside = False
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line == header:
            inside = True
            continue
        if line == footer:
            inside = False
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True, symlinks=True)
    else:
        shutil.copytree(src, dst, symlinks=True)


def rm(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)


# ------------------------------------------------------------------- procesos


def which(name: str) -> str | None:
    return shutil.which(name)


def have(name: str) -> bool:
    return which(name) is not None


def run(
    argv: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
    check: bool = False,
    quiet: bool = True,
    sudo: bool = False,
) -> subprocess.CompletedProcess[str]:
    if sudo and os.name != "nt" and os.geteuid() != 0:
        argv = ["sudo", "-p", ""] + argv
    log("$ " + " ".join(argv))
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    try:
        result = subprocess.run(
            argv,
            cwd=str(cwd) if cwd else None,
            env=full_env,
            text=True,
            capture_output=quiet,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        raise RuntimeError(f"comando no encontrado: {argv[0]}") from None
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"timeout tras {timeout}s: {' '.join(argv)}") from exc
    if not quiet:
        return result
    if result.stdout:
        for line in result.stdout.splitlines():
            log(line)
    if result.stderr:
        for line in result.stderr.splitlines():
            log(line)
    if check and result.returncode != 0:
        raise RuntimeError(f"falló ({result.returncode}): {' '.join(argv)}")
    return result


def run_capture(argv: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(
            argv, text=True, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def sudo_prefix() -> list[str]:
    if os.name == "nt" or os.geteuid() == 0:
        return []
    if not have("sudo"):
        return []
    if run_capture(["sudo", "-n", "true"])[0] == 0:
        return ["sudo", "-n"]
    return ["sudo", "-S", "-p", ""]


_SUDO_PASS_LOADED = False


def sudo_run(argv: list[str], timeout: int = 900) -> subprocess.CompletedProcess[str]:
    """Ejecuta con sudo reutilizando la contrasena capturada (modo panel)."""
    global _SUDO_PASS_LOADED
    prefix = sudo_prefix()
    if not prefix:
        return run(argv, timeout=timeout)
    if prefix == ["sudo", "-S", "-p", ""]:
        passfile = Path(os.environ.get("NUI_STATE_DIR", PATHS.state_dir)) / "sudo-pass"
        if not passfile.is_file() and not _SUDO_PASS_LOADED:
            if PATHS.is_windows:
                return run(argv, timeout=timeout)
            try:
                with open("/dev/tty", "r+") as tty:
                    tty.write("Contrasena sudo: ")
                    tty.flush()
                    secret = getpass.getpass("", stream=tty)
                check = subprocess.run(
                    ["sudo", "-S", "-p", "", "-v"],
                    input=secret + "\n",
                    text=True,
                    capture_output=True,
                    check=False,
                )
                if check.returncode == 0:
                    passfile.parent.mkdir(parents=True, exist_ok=True)
                    passfile.write_text(secret + "\n", encoding="utf-8")
                    os.chmod(passfile, 0o600)
            except (OSError, EOFError):
                pass
            _SUDO_PASS_LOADED = True
        if passfile.is_file():
            secret = passfile.read_text(encoding="utf-8").splitlines()[0]
            p = subprocess.run(
                prefix + argv,
                input=secret + "\n",
                text=True,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            _echo(p)
            return p
    try:
        p = subprocess.run(prefix + argv, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc)) from None
    _echo(p)
    return p


def _echo(p: subprocess.CompletedProcess[str]) -> None:
    for line in (p.stdout or "").splitlines():
        log(line)
    for line in (p.stderr or "").splitlines():
        log(line)


# -------------------------------------------------------------------- red/zip


def download(url: str, dst: Path, sha256: str | None = None, timeout: int = 300) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    last: Exception | None = None
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, headers=_HTTP_UA)
            with urllib.request.urlopen(req, timeout=timeout) as response, dst.open("wb") as out:
                shutil.copyfileobj(response, out)
            if sha256:
                got = hashlib.sha256(dst.read_bytes()).hexdigest()
                if got.lower() != sha256.lower():
                    dst.unlink(missing_ok=True)
                    raise RuntimeError(f"checksum incorrecto para {dst.name}: {got}")
            return
        except Exception as exc:  # noqa: BLE001 - reintento con cualquier error de red
            last = exc
            if attempt < 3:
                time.sleep(attempt)
    raise RuntimeError(f"descarga fallida: {url}: {last}")


def extract_zip(src: Path, dst: Path) -> None:
    with zipfile.ZipFile(src) as z:
        z.extractall(dst)


def extract_tar_gz(src: Path, dst: Path) -> None:
    with tarfile.open(src, "r:gz") as tar:
        tar.extractall(dst, filter="data") if sys.version_info >= (3, 12) else tar.extractall(dst)


def find_file(root: Path, name: str) -> Path | None:
    for p in root.rglob(name):
        if p.is_file():
            return p
    return None


def install_user_bin(name: str, url: str, inner: str = "", exe: str = "") -> Path | None:
    """Instala un binario user-space (fallback sin sudo)."""
    dest = PATHS.local_bin / (exe or name)
    if have(name) or dest.exists():
        env_path_add(PATHS.local_bin)
        return dest
    try:
        with tempfile.TemporaryDirectory(prefix="dotfiles-bin-") as tmp:
            tmp_path = Path(tmp)
            archive = tmp_path / "pkg"
            download(url, archive)
            if zipfile.is_zipfile(archive):
                extract_zip(archive, tmp_path / "x")
            else:
                extract_tar_gz(archive, tmp_path / "x")
            root = tmp_path / "x"
            src = root / inner if inner and (root / inner).is_file() else find_file(root, exe or name)
            if not src:
                return None
            PATHS.local_bin.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            if not IS_WINDOWS:
                os.chmod(dest, 0o755)
    except (OSError, RuntimeError, zipfile.BadZipFile, tarfile.TarError) as exc:
        warn(f"No se pudo instalar {name}: {exc}")
        return None
    env_path_add(PATHS.local_bin)
    return dest


# ------------------------------------------------------------------- entorno


def env_path_add(directory: Path) -> None:
    """Persiste un directorio en PATH (env.sh/registro) y en el proceso actual."""
    if not directory:
        return
    directory = Path(directory)
    if IS_WINDOWS:
        _windows_path_add(directory)
        return
    f = PATHS.env_file
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.touch(mode=0o600)
    text = f.read_text(encoding="utf-8", errors="ignore") if f.exists() else ""
    quoted = shlex_quote(str(directory))
    marker = f"_dotfiles_dir={quoted}"
    if marker not in text:
        block = (
            f"{marker}\n"
            'case ":$PATH:" in *":$_dotfiles_dir:"*) ;; *) PATH="$_dotfiles_dir:$PATH"; export PATH ;; esac\n'
        )
        with f.open("a", encoding="utf-8") as out:
            out.write(block)
    cur = os.environ.get("PATH", "")
    if str(directory) not in cur.split(os.pathsep):
        os.environ["PATH"] = str(directory) + os.pathsep + cur


def shlex_quote(value: str) -> str:
    import shlex

    return shlex.quote(value)


def _windows_path_add(directory: Path) -> None:
    s = str(directory)
    cur = os.environ.get("PATH", "")
    if s not in cur.split(";"):
        os.environ["PATH"] = s + ";" + cur
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_ALL_ACCESS)
        try:
            raw, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            raw, kind = "", winreg.REG_EXPAND_SZ
        parts = [p for p in raw.split(";") if p]
        if s not in parts:
            parts.insert(0, s)
            winreg.SetValueEx(key, "Path", 0, kind, ";".join(parts))
        winreg.CloseKey(key)
    except OSError:
        pass
    # env.ps1 se mantiene como integracion de perfiles (dato, no ejecutable).
    f = PATHS.env_file
    f.parent.mkdir(parents=True, exist_ok=True)
    line = f"$env:Path = '{s}' + [IO.Path]::PathSeparator + $env:Path"
    text = f.read_text(encoding="utf-8", errors="ignore") if f.exists() else ""
    if s not in text:
        with f.open("a", encoding="utf-8") as out:
            out.write(line + "\n")


def refresh_session_path() -> None:
    """Relee PATH del registro (Windows) o del env file (POSIX)."""
    if IS_WINDOWS:
        try:
            import winreg

            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
            try:
                raw, _ = winreg.QueryValueEx(key, "Path")
            finally:
                winreg.CloseKey(key)
            machine = os.environ.get("PATH", "")
            os.environ["PATH"] = ";".join(p for p in (raw, machine) if p)
        except OSError:
            pass
        return
    try:
        for line in PATHS.env_file.read_text(encoding="utf-8").splitlines():
            m = re.match(r"_dotfiles_dir=(.+)$", line)
            if not m:
                continue
            raw = m.group(1)
            if len(raw) >= 2 and raw[0] == raw[-1] == "'":
                raw = raw[1:-1].replace("'\\''", "'")
            if raw and raw not in os.environ.get("PATH", "").split(os.pathsep):
                os.environ["PATH"] = raw + os.pathsep + os.environ.get("PATH", "")
    except OSError:
        pass


def set_user_env(name: str, value: str) -> None:
    """Variable de usuario persistente (registro en Windows; env.sh en POSIX)."""
    if IS_WINDOWS:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_ALL_ACCESS)
        try:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        finally:
            winreg.CloseKey(key)
        os.environ[name] = value
        return
    os.environ[name] = value
    f = PATHS.env_file
    f.parent.mkdir(parents=True, exist_ok=True)
    text = f.read_text(encoding="utf-8", errors="ignore") if f.exists() else ""
    line_re = re.compile(rf"^export {re.escape(name)}=.*$", re.MULTILINE)
    line = f"export {name}={shlex_quote(value)}"
    text = line_re.sub(line, text) if line_re.search(text) else text + line + "\n"
    atomic_write(f, text, 0o600)


def get_user_env(name: str) -> str:
    if IS_WINDOWS:
        try:
            import winreg

            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
            try:
                return str(winreg.QueryValueEx(key, name)[0])
            finally:
                winreg.CloseKey(key)
        except OSError:
            return ""
    try:
        for line in PATHS.env_file.read_text(encoding="utf-8").splitlines():
            m = re.match(rf"export {re.escape(name)}=(.*)$", line)
            if m:
                raw = m.group(1)
                if len(raw) >= 2 and raw[0] == raw[-1] == "'":
                    raw = raw[1:-1].replace("'\\''", "'")
                return raw
    except OSError:
        pass
    return os.environ.get(name, "")


# --------------------------------------------------------------- paquetes SO


PKG_MGRS = ("apt-get", "dnf", "pacman", "zypper", "apk")


def pkg_manager() -> str | None:
    for mgr in PKG_MGRS:
        if have(mgr):
            return mgr
    return None


def pkg_install(names: list[str], timeout: int = 900) -> bool:
    if not names:
        return True
    mgr = pkg_manager()
    if not mgr:
        warn(f"No hay gestor de paquetes conocido; instala: {' '.join(names)}")
        return False
    if mgr == "apt-get":
        sudo_run(["apt-get", "update"], timeout=timeout)
        argv = ["apt-get", "install", "-y", "--no-install-recommends", *names]
    elif mgr == "dnf":
        sudo_run(["dnf", "makecache"], timeout=timeout)
        argv = ["dnf", "install", "-y", *names]
    elif mgr == "pacman":
        sudo_run(["pacman", "-Sy", "--noconfirm"], timeout=timeout)
        argv = ["pacman", "-S", "--noconfirm", *names]
    elif mgr == "zypper":
        argv = ["zypper", "--non-interactive", "install", *names]
    else:
        argv = ["apk", "add", "--no-cache", *names]
    p = sudo_run(argv, timeout=timeout)
    if p.returncode != 0:
        warn(f"No se pudieron instalar: {' '.join(names)}")
        return False
    return True


# ------------------------------------------------------------------ otros SO


def copy_clipboard(text: str) -> bool:
    if IS_WINDOWS:
        try:
            subprocess.run(["clip.exe"], input=text, text=True, check=True, timeout=10)
            return True
        except (OSError, subprocess.SubprocessError):
            return False
    for argv in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
        if have(argv[0]):
            try:
                subprocess.run(argv, input=text, text=True, check=True, timeout=10)
                return True
            except (OSError, subprocess.SubprocessError):
                continue
    return False


def open_url(url: str) -> bool:
    try:
        if IS_WINDOWS:
            os.startfile(url)  # type: ignore[attr-defined]
            return True
        if have("xdg-open"):
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    except OSError:
        pass
    return False


def seed_known_hosts() -> bool:
    src = PATHS.repo / "config" / "ssh" / "known_hosts"
    if not src.is_file():
        return False
    dst = PATHS.ssh_dir / "known_hosts"
    PATHS.ssh_dir.mkdir(parents=True, exist_ok=True)
    if not IS_WINDOWS:
        os.chmod(PATHS.ssh_dir, 0o700)
    existing = dst.read_text(encoding="utf-8", errors="ignore") if dst.is_file() else ""
    add = [line for line in src.read_text(encoding="utf-8").splitlines() if line and line not in existing]
    if add:
        backup(dst)
        with dst.open("a", encoding="utf-8") as out:
            for line in add:
                out.write(line + "\n")
    if not IS_WINDOWS:
        os.chmod(dst, 0o600)
    return True


def ssh_test(target: str, known_hosts: Path | None = None) -> bool:
    kh = known_hosts or (PATHS.repo / "config" / "ssh" / "known_hosts")
    argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
    if kh.is_file():
        argv += ["-o", "UserKnownHostsFile=" + str(kh), "-o", "StrictHostKeyChecking=yes"]
    rc, out = run_capture(argv + [target])
    return any(s in out.lower() for s in ("successfully authenticated", "authenticated via ssh key", "logged in as"))


def npm() -> str | None:
    return which("npm") or which("npm.cmd")


def npm_global_prefix() -> Path:
    return PATHS.project / "npm"


def npm_install_global(package: str) -> bool:
    exe = npm()
    if not exe:
        warn("npm no disponible")
        return False
    prefix = npm_global_prefix()
    prefix.mkdir(parents=True, exist_ok=True)
    p = run([exe, "install", "-g", package], env={"NPM_CONFIG_PREFIX": str(prefix)}, timeout=900)
    if p.returncode == 0:
        env_path_add(prefix if not IS_WINDOWS else prefix)
        return True
    warn(f"npm install -g {package} fallo")
    return False


def machine_arch() -> str:
    """Arquitectura del host sin os.uname (no existe en Windows)."""
    machine = ""
    try:
        machine = platform.machine()
    except (AttributeError, OSError):
        pass
    machine = (machine or os.environ.get("PROCESSOR_ARCHITECTURE", "")).lower()
    return "arm64" if machine in ("aarch64", "arm64") else "x64"


def node_install(version: str) -> bool:
    arch = machine_arch()
    root = PATHS.project / "node"
    if IS_WINDOWS:
        url = f"https://nodejs.org/dist/{version}/node-{version}-win-{arch}.zip"
        archive = PATHS.project / "node.zip"
    else:
        arch = "arm64" if arch == "arm64" else "x64"
        url = f"https://nodejs.org/dist/{version}/node-{version}-linux-{arch}.tar.gz"
        archive = PATHS.project / "node.tar.gz"
    try:
        download(url, archive)
        tmp = PATHS.project / "node.tmp"
        rm(tmp)
        tmp.mkdir(parents=True, exist_ok=True)
        if IS_WINDOWS:
            extract_zip(archive, tmp)
        else:
            extract_tar_gz(archive, tmp)
        src = next((p for p in tmp.iterdir() if p.is_dir() and p.name.startswith("node-")), None)
        if not src:
            raise RuntimeError("el paquete de Node no tiene el layout esperado")
        rm(root)
        shutil.move(str(src), str(root))
    except (OSError, RuntimeError, zipfile.BadZipFile, tarfile.TarError) as exc:
        warn(f"No se pudo instalar Node {version}: {exc}")
        return False
    finally:
        rm(archive)
        rm(PATHS.project / "node.tmp")
    bindir = root if IS_WINDOWS else root / "bin"
    env_path_add(bindir)
    return True


def read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path} no contiene un objeto JSON")
    return data


def write_json(path: Path, data: dict) -> None:
    backup(path)
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", file_mode(path, 0o600))


def version_tuple(value: str) -> tuple[int, int, int]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", value)
    if not m:
        return (0, 0, 0)
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def command_version(binary: str, args: list[str] | None = None) -> str:
    rc, out = run_capture([binary] + (args or ["--version"]))
    return out.splitlines()[0].strip() if out else ""


# Cada paso es un proceso nuevo: aplica al PATH lo que dejaron los anteriores.
refresh_session_path()
