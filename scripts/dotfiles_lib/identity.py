"""Identidad Git/SSH multi-cuenta, sin Bash ni PowerShell.

Modelo:
  - cuenta personal obligatoria (id_ed25519_personal, .gitconfig-personal);
  - hasta 3 espacios opcionales (~/<Espacio>, id_ed25519_<slug>,
    .gitconfig-<slug>, alias SSH git-<slug>);
  - manifiesto JSON en ~/.config/enviroment-dotfiles/git-accounts.json;
  - ~/.ssh/config y ~/.gitconfig solo se tocan dentro de su bloque gestionado.
"""

from __future__ import annotations

import os
import re
import shutil
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import common
from .common import PATHS, log, warn

SSH_HEADER = "# >>> dotfiles-managed (setup-git-identity) - no editar entre los marcadores"
SSH_FOOTER = "# <<< dotfiles-managed"
GC_HEADER = "# >>> dotfiles-gitconfig (setup-git-identity) - no editar"
GC_FOOTER = "# <<< dotfiles-gitconfig"


def _platform(value: str) -> str:
    return "bitbucket" if value.strip().lower() == "bitbucket" else "github"


def _host(platform: str) -> str:
    return "bitbucket.org" if platform == "bitbucket" else "github.com"


def _ssh_host(platform: str) -> str:
    return "ssh.bitbucket.org" if platform == "bitbucket" else "github.com"


def platform_url(platform: str) -> str:
    if platform == "bitbucket":
        return "https://bitbucket.org/account/settings/ssh-keys/"
    return "https://github.com/settings/ssh/new"


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9_-]", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text


def _valid(label: str, value: str) -> bool:
    if any(ord(ch) < 32 for ch in value):
        log(f"{label} contiene caracteres de control; valor rechazado")
        return False
    if "[" in value or "]" in value:
        log(f"{label} contiene '[' o ']'; valor rechazado")
        return False
    return True


@dataclass
class Account:
    espacio: str
    platform: str
    name: str
    email: str
    slug: str
    folder: Path = field(default_factory=Path)

    def as_dict(self) -> dict[str, str]:
        return {
            "espacio": self.espacio,
            "platform": self.platform,
            "name": self.name,
            "email": self.email,
            "slug": self.slug,
            "folder": str(self.folder),
        }


def load_accounts() -> dict:
    try:
        return common.read_json(PATHS.accounts)
    except (OSError, ValueError):
        return {}


def _ask(results: dict[str, str], name: str, env_name: str, default: str = "") -> str:
    value = results.get(name, "") if results else ""
    if not value:
        value = os.environ.get(env_name, "")
    return value or default


def _prompt(label: str, default: str = "") -> str:
    if os.environ.get("NUI_NONINTERACTIVE") or common.PANEL:
        return default
    try:
        answer = input(f"{label} ")
    except EOFError:
        return default
    return answer.strip() or default


def _collect(results: dict[str, str]) -> tuple[tuple[str, str, str], list[Account]]:
    personal = (
        _platform(_ask(results, "p_platform", "GIT_PERSONAL_PLATFORM", "github")),
        _ask(results, "p_name", "GIT_PERSONAL_NAME") or _prompt("Nombre personal:"),
        _ask(results, "p_email", "GIT_PERSONAL_EMAIL") or _prompt("Email personal:"),
    )
    raw_count = _ask(results, "acc_count", "GIT_ACC_COUNT", "0") or "0"
    count = int(raw_count) if raw_count in {"0", "1", "2", "3"} else 0
    accounts: list[Account] = []
    for index in range(1, count + 1):
        prefix = f"acc{index}"
        espacio = _ask(results, f"{prefix}_espacio", f"GIT_ACC{index}_ESPACIO")
        if not espacio:
            espacio = _prompt(f"Espacio {index} (carpeta en tu home; vacio ignora):")
        if not espacio:
            log(f"Cuenta {index} sin espacio; omitida")
            continue
        platform = _platform(_ask(results, f"{prefix}_platform", f"GIT_ACC{index}_PLATFORM", "github"))
        name = _ask(results, f"{prefix}_name", f"GIT_ACC{index}_NAME")
        email = _ask(results, f"{prefix}_email", f"GIT_ACC{index}_EMAIL")
        if not name and not email:
            name, email = personal[1], personal[2]
            log(f"Cuenta {index}: sin nombre/email; se usan los personales")
        if not name or not email:
            log(f"Cuenta {index} incompleta; omitida")
            continue
        if espacio.startswith(".") or "/" in espacio or "\\" in espacio:
            log(f"Espacio invalido ('{espacio}'); cuenta omitida")
            continue
        if not _valid(f"Nombre de la cuenta '{espacio}'", name) or not _valid(
            f"Email de la cuenta '{espacio}'", email
        ):
            continue
        slug = slugify(espacio)
        if not slug:
            log(f"No se pudo normalizar el espacio '{espacio}'; cuenta omitida")
            continue
        if any(acc.slug == slug for acc in accounts):
            log(f"Espacio duplicado ({slug}); cuenta omitida")
            continue
        folder = PATHS.home / espacio
        for acc in accounts:
            a, b = folder.resolve(), acc.folder.resolve()
            if b.is_relative_to(a) or a.is_relative_to(b):
                log(f"La carpeta '{espacio}' se solapa con otra cuenta; omitida")
                break
        else:
            if folder.is_dir() and any(folder.iterdir()):
                log(f"Aviso: {folder} ya existe con contenido; no se toca nada")
            folder.mkdir(parents=True, exist_ok=True)
            accounts.append(Account(espacio, platform, name, email, slug, folder))
    return personal, accounts


def _keygen(path: Path, email: str) -> bool:
    if path.is_file():
        return True
    log(f"Generando clave {path.name}...")
    try:
        common.run(
            ["ssh-keygen", "-t", "ed25519", "-C", email, "-f", str(path), "-N", ""],
            timeout=120,
            check=True,
        )
    except (OSError, RuntimeError) as exc:
        warn(f"No se pudo generar {path.name}: {exc}")
        return False
    if not common.IS_WINDOWS:
        os.chmod(path, 0o600)
        pub = path.with_suffix(path.suffix + ".pub")
        if pub.is_file():
            os.chmod(pub, 0o644)
    _add_to_agent(path)
    return True


def _add_to_agent(key: Path) -> None:
    if not os.environ.get("SSH_AUTH_SOCK") or not common.have("ssh-add"):
        return
    if common.run_capture(["ssh-add", str(key)])[0] != 0:
        log(f"No se pudo agregar {key.name} al ssh-agent")


def _ssh_config_block(personal: tuple[str, str, str], accounts: list[Account]) -> str:
    platform = personal[0]
    host = _ssh_host(platform)
    lines = [
        f"Host {host}",
        f"    HostName {host}",
        "    User git",
        "    IdentityFile ~/.ssh/id_ed25519_personal",
        "    IdentitiesOnly yes",
    ]
    if platform == "bitbucket":
        lines[0] = "Host bitbucket.org ssh.bitbucket.org"
    compat = next((acc for acc in accounts if acc.platform == "bitbucket"), None)
    if compat:
        lines += [
            "Host bitbucket-nuxiba",
            "    HostName ssh.bitbucket.org",
            "    User git",
            f"    IdentityFile ~/.ssh/id_ed25519_{compat.slug}",
            "    IdentitiesOnly yes",
        ]
    for acc in accounts:
        lines += [
            f"Host git-{acc.slug}",
            f"    HostName {_ssh_host(acc.platform)}",
            "    User git",
            f"    IdentityFile ~/.ssh/id_ed25519_{acc.slug}",
            "    IdentitiesOnly yes",
        ]
    return "\n".join(lines)


def _git_path(path: Path) -> str:
    """Ruta apta para git config: la barra invertida es escape y rompe el archivo."""
    # as_posix() solo cambia el separador de la plataforma; Windows siempre '/'.
    return path.as_posix().replace("\\", "/")


def _gitconfig_block(personal: tuple[str, str, str], accounts: list[Account], keep_legacy: bool) -> str:
    home = _git_path(PATHS.home)
    lines = [
        "[include]",
        f"    path = {home}/.config/git/theme.gitconfig",
        f'[includeIf "gitdir:{home}/"]',
        f"    path = {home}/.gitconfig-personal",
    ]
    if keep_legacy:
        lines += [
            f'[includeIf "gitdir:{home}/Documents/Repositorios/"]',
            f"    path = {home}/.gitconfig-nuxiba",
        ]
    for acc in accounts:
        lines += [
            f'[includeIf "gitdir:{_git_path(acc.folder)}/"]',
            f"    path = {home}/.gitconfig-{acc.slug}",
        ]
    return "\n".join(lines)


def _instead_block(slug: str, platform: str) -> str:
    if platform == "bitbucket":
        return (
            f'[url "git@git-{slug}:"]\n'
            "    insteadOf = git@bitbucket.org:\n"
            "    insteadOf = ssh://git@ssh.bitbucket.org/\n"
            "    insteadOf = ssh://git@bitbucket.org:\n"
        )
    return f'[url "git@git-{slug}:"]\n    insteadOf = git@github.com:\n'


def _write_profile(path: Path, name: str, email: str, slug: str = "", platform: str = "") -> None:
    existing = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
    text = existing or f"[user]\n    name = {name}\n    email = {email}\n"
    if common.have("git"):
        tmp = Path(str(path) + ".dotfiles.tmp")
        tmp.write_text(existing, encoding="utf-8")
        try:
            common.run(["git", "config", "--file", str(tmp), "user.name", name], timeout=30, check=True)
            common.run(["git", "config", "--file", str(tmp), "user.email", email], timeout=30, check=True)
            text = tmp.read_text(encoding="utf-8")
        except (OSError, RuntimeError) as exc:
            # Un ~/.gitconfig invalido rompe cualquier 'git config', incluso con
            # --file; el perfil se escribe a mano para que el paso pueda repararlo.
            warn(f"git config fallo ({exc}); se escribe el perfil directamente")
        finally:
            tmp.unlink(missing_ok=True)
    if slug and f"git-{slug}:" not in text:
        text = text.rstrip("\n") + "\n\n" + _instead_block(slug, platform)
    common.backup(path)
    common.atomic_write(path, text, 0o600)


def _migrate_legacy(accounts: list[Account], results: dict[str, str]) -> bool:
    legacy = PATHS.home / "Documents" / "Repositorios"
    gitconfig = PATHS.gitconfig
    legacy_include = gitconfig.is_file() and "Documents/Repositorios" in gitconfig.read_text(
        encoding="utf-8", errors="ignore"
    )
    has_content = legacy.is_dir() and any(legacy.iterdir())
    migrate = os.environ.get("GIT_MIGRATE_LEGACY", "0") == "1"
    if len(accounts) == 1 and has_content and not migrate and not common.PANEL:
        migrate = common.confirm(f"Mover el contenido de {legacy} a {accounts[0].folder}?")
    if len(accounts) == 1 and has_content and migrate:
        target = accounts[0].folder
        if target.resolve() == legacy.resolve():
            log("Migracion: la carpeta del espacio ya es la legacy; no se mueve nada")
            return legacy_include
        target.mkdir(parents=True, exist_ok=True)
        moved = 0
        for item in list(legacy.iterdir()):
            try:
                shutil.move(str(item), str(target / item.name))
                moved += 1
            except OSError:
                continue
        log(f"Migracion: {moved} elementos de {legacy} -> {target}")
        try:
            legacy.rmdir()
        except OSError:
            pass
        return False
    if legacy_include and (PATHS.home / ".gitconfig-nuxiba").is_file():
        log("Esquema viejo: se conserva el include de ~/Documents/Repositorios")
        return True
    return False


def setup(results: dict[str, str] | None = None) -> int:
    results = results or common.read_results()
    PATHS.ssh_dir.mkdir(parents=True, exist_ok=True)
    if not common.IS_WINDOWS:
        os.chmod(PATHS.ssh_dir, 0o700)
    PATHS.config.mkdir(parents=True, exist_ok=True)

    personal, accounts = _collect(results)
    platform, name, email = personal
    if not name or not email:
        log("Identidad personal omitida (nombre/email vacios).")
        return 0
    if not _valid("Nombre personal", name) or not _valid("Email personal", email):
        return 1

    keys_ok: list[Account] = []
    personal_key = PATHS.ssh_dir / "id_ed25519_personal"
    if not _keygen(personal_key, email):
        warn("No se pudo generar la clave personal.")
        return 1
    for acc in accounts:
        key = PATHS.ssh_dir / f"id_ed25519_{acc.slug}"
        if _keygen(key, acc.email):
            keys_ok.append(acc)
        else:
            warn(f"Cuenta {acc.espacio} desactivada (sin clave)")
    accounts = keys_ok

    keep_legacy = _migrate_legacy(accounts, results)

    ssh = PATHS.ssh_dir / "config"
    if common.managed_block(ssh, SSH_HEADER, SSH_FOOTER, _ssh_config_block(personal, accounts), "prepend", 0o600):
        if not common.IS_WINDOWS:
            os.chmod(ssh, 0o600)
        log("~/.ssh/config: seccion gestionada actualizada")
    else:
        warn("No se modifico ~/.ssh/config (bloque gestionado incompleto)")

    if common.managed_block(
        PATHS.gitconfig, GC_HEADER, GC_FOOTER, _gitconfig_block(personal, accounts, keep_legacy), "prepend", 0o644
    ):
        log("~/.gitconfig: includes por carpeta actualizados")
    else:
        warn("No se modifico ~/.gitconfig (bloque gestionado incompleto)")

    personal_profile = PATHS.home / ".gitconfig-personal"
    if not personal_profile.is_file():
        _write_profile(personal_profile, name, email)
    else:
        if not common.IS_WINDOWS:
            os.chmod(personal_profile, 0o600)
        log(f"{personal_profile} ya existe; se conserva")

    for acc in accounts:
        profile = PATHS.home / f".gitconfig-{acc.slug}"
        if not profile.is_file():
            _write_profile(profile, acc.name, acc.email, acc.slug, acc.platform)
        elif f"git-{acc.slug}:" not in profile.read_text(encoding="utf-8", errors="ignore"):
            common.backup(profile)
            with profile.open("a", encoding="utf-8") as fh:
                fh.write("\n" + _instead_block(acc.slug, acc.platform))
            log(f"Se agrego el enrutamiento SSH a {profile}")
        else:
            log(f"{profile} ya existe; se conserva")
        if not common.IS_WINDOWS:
            os.chmod(profile, 0o600)

    manifest = {
        "personal": {"platform": platform, "name": name, "email": email},
        "accounts": [acc.as_dict() for acc in accounts],
    }
    common.write_json(PATHS.accounts, manifest)

    _summaries(personal, accounts)
    public = [PATHS.ssh_dir / "id_ed25519_personal.pub"] + [
        PATHS.ssh_dir / f"id_ed25519_{acc.slug}.pub" for acc in accounts
    ]
    common.atomic_write(
        PATHS.home / "claves-ssh.txt",
        "\n".join(
            [f"=== Personal/{platform} (pegar en {platform_url(platform)})"]
            + [public[0].read_text(encoding="utf-8").strip() if public[0].is_file() else ""]
            + [
                line
                for acc, pub in zip(accounts, public[1:])
                for line in (
                    f"=== {acc.espacio}/{acc.platform} (pegar en {platform_url(acc.platform)})",
                    pub.read_text(encoding="utf-8").strip() if pub.is_file() else "",
                )
            ]
        )
        + "\n",
        0o600,
    )
    log("Todas las claves publicas guardadas en ~/claves-ssh.txt (0600)")
    if common.seed_known_hosts():
        log("Host keys de GitHub/Bitbucket fijadas en ~/.ssh/known_hosts")
    else:
        warn("No se pudieron fijar las host keys en ~/.ssh/known_hosts")
    log("Claves preparadas. El paso 'Registrar y probar llaves SSH' las copia y comprueba.")
    return 0


def _fingerprint(pub: Path) -> str:
    if not pub.is_file() or not common.have("ssh-keygen"):
        return "?"
    _, out = common.run_capture(["ssh-keygen", "-lf", str(pub)])
    fields = out.split()
    return fields[1] if len(fields) > 1 else "?"


def _summaries(personal: tuple[str, str, str], accounts: list[Account]) -> None:
    log(
        f"Personal ({personal[0]}): ~/.ssh/id_ed25519_personal.pub "
        f"({_fingerprint(PATHS.ssh_dir / 'id_ed25519_personal.pub')})"
    )
    for acc in accounts:
        log(
            f"{acc.espacio} ({acc.platform}): ~/.ssh/id_ed25519_{acc.slug}.pub "
            f"({_fingerprint(PATHS.ssh_dir / f'id_ed25519_{acc.slug}.pub')})"
        )
    log("Guarda las claves publicas en tus plataformas.")


# ------------------------------------------------------------ registrar/prueba


def ssh_test(target: str) -> bool:
    known = PATHS.repo / "config" / "ssh" / "known_hosts"
    argv = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
    if known.is_file():
        argv += ["-o", f"UserKnownHostsFile={known}", "-o", "StrictHostKeyChecking=yes"]
    else:
        warn("Falta config/ssh/known_hosts pinnado; no se aceptaran hosts nuevos")
    _, out = common.run_capture(argv + [target])
    return any(
        marker in out.lower()
        for marker in ("successfully authenticated", "authenticated via ssh key", "logged in as")
    )


def _show_key(title: str, pub: Path, url: str) -> None:
    print(f"##title {title}" if common.PANEL else f"--- {title}")
    text = pub.read_text(encoding="utf-8").strip() if pub.is_file() else ""
    for line in text.splitlines():
        log(line)
    if text and common.copy_clipboard(text):
        log(f"Llave {title} copiada al portapapeles")
    else:
        warn("No hay portapapeles disponible; copia la linea publica mostrada arriba")
        dump = PATHS.home / "claves-ssh.txt"
        with dump.open("a", encoding="utf-8") as fh:
            fh.write(f"=== {title} (pegar en {url})\n{text}\n")
        if not common.IS_WINDOWS:
            os.chmod(dump, 0o600)
        log(f"Respaldo: {dump}")
    if common.open_url(url):
        log(f"Plataforma abierta: {url}")
    else:
        log(f"Abre manualmente: {url}")
    log("Pega la llave como una NUEVA llave SSH en la plataforma")


def _wait_auth(target: str, timeout: int = 120, interval: int = 5) -> bool:
    """Sin prompt en el panel: reintenta ssh -T hasta que registres la llave."""
    if not common.have("ssh"):
        warn("No se encontro ssh en PATH; no se puede comprobar la llave")
        return False
    log(f"Esperando a que registres la llave (ssh -T a {target} cada {interval}s, max {timeout}s)")
    deadline = time.time() + timeout
    while True:
        if ssh_test(target):
            return True
        if time.time() >= deadline:
            return False
        time.sleep(interval)


def register() -> int:
    manifest = load_accounts()
    if not manifest:
        log("Sin manifiesto de cuentas git; prueba omitida (relanza el paso de identidad)")
        return 0
    personal = manifest.get("personal", {})
    entries = [
        (
            f"Cuenta personal ({'Bitbucket' if personal.get('platform') == 'bitbucket' else 'GitHub'})",
            f"git@{_host(personal.get('platform', 'github'))}",
            PATHS.ssh_dir / "id_ed25519_personal.pub",
            personal.get("platform", "github"),
        )
    ]
    for acc in manifest.get("accounts", []):
        entries.append(
            (
                f"Espacio {acc.get('espacio')}",
                f"git-{acc.get('slug')}",
                PATHS.ssh_dir / f"id_ed25519_{acc.get('slug')}.pub",
                acc.get("platform", "github"),
            )
        )
    total = len(entries)
    for order, (title, target, pub, platform) in enumerate(entries, start=1):
        if not pub.is_file():
            log(f"{title} sin clave ({pub}); omitido")
            continue
        common.progress(order * 100 // total)
        _show_key(title, pub, platform_url(platform))
        if common.PANEL:
            ok = _wait_auth(target)
            log(f"{title}: {'autenticado' if ok else 'sin confirmar; registra la llave y repite el paso'}")
        elif common.confirm(f"Llave {order}/{total} registrada en {title}. Comprobar ahora?"):
            log(f"{title} {'OK' if ssh_test(target) else 'falla (revisa que la clave este agregada)'}")
        else:
            log(f"Comprobacion de {title} omitida; puedes volver a ejecutar este paso")
    common.progress(100)
    log("Registro y comprobacion SSH finalizados")
    return 0
