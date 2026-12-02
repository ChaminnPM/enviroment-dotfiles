"""Sync publico: pull/push/doctor de los assets de config/opencode.

Sustituye a scripts/sync.sh. Sin rsync obligatorio: copia con shutil y solo
borra extras con --delete explicito.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from . import common, packages, theme
from .common import PATHS, log, warn

REPO_URL = os.environ.get("REPO_URL", "https://github.com/ChaminnPM/enviroment-dotfiles.git")

PUBLIC_PATHS = (
    "AGENTS.md",
    "cli.json",
    "opencode.jsonc",
    "tui.jsonc",
    "package.json",
    "package-lock.json",
    "service.json.example",
    "agents/lua-qa.md",
    "agents/net-qa.md",
    "agents/react-qa.md",
    "plugins/",
    "themes/",
    "skills/generate-test-cases/",
    "skills/generate-tests/",
    "skills/graphify/",
    "skills/security-audit/",
    "memory/skills-best-practices.md",
)


def _dry() -> bool:
    return os.environ.get("NUI_DRY_RUN", "") in ("1", "true")


def _delete() -> bool:
    return os.environ.get("SYNC_DELETE", "") == "1"


def _copy(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    if _dry():
        log(f"[dry-run] {src} -> {dst}")
        return
    if src.is_dir():
        common.copy_tree(src, dst)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _sync_path(rel: str, src_root: Path, dst_root: Path) -> None:
    src, dst = src_root / rel, dst_root / rel
    if not src.exists():
        return
    if _dry():
        log(f"[dry-run] {src} -> {dst}")
        return
    _mirror(src, dst)


def _mirror(src: Path, dst: Path) -> None:
    _copy(src, dst)
    if _delete() and src.is_dir() and dst.is_dir():
        keep = {p.relative_to(src) for p in src.rglob("*")}
        for extra in dst.rglob("*"):
            if extra.relative_to(dst) not in keep and extra.is_file():
                extra.unlink()
                log(f"borrado: {extra}")


def _repo() -> tuple[Path, bool]:
    if (PATHS.repo / ".git").is_dir():
        return PATHS.repo, False
    tmp = Path(tempfile.mkdtemp(prefix="dotfiles-sync-"))
    log(f"Clonando {REPO_URL} en {tmp}")
    result = common.run(["git", "clone", "--depth", "50", REPO_URL, str(tmp)], timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"No se pudo clonar {REPO_URL}")
    return tmp, True


def pull() -> int:
    warm, ephemeral = _repo()
    try:
        if not ephemeral and not _dry():
            common.run(["git", "-C", str(warm), "pull", "--rebase", "--autostash"], timeout=300)
        for rel in PUBLIC_PATHS:
            _sync_path(rel, warm / "config" / "opencode", PATHS.opencode)
        source_theme = warm / "config" / "theme"
        if source_theme.is_dir() and _dry():
            log(f"[dry-run] {source_theme} -> {PATHS.theme_dir}")
        elif source_theme.is_dir():
            PATHS.theme_dir.mkdir(parents=True, exist_ok=True)
            for item in source_theme.iterdir():
                shutil.copy2(item, PATHS.theme_dir / item.name)
            log(f"Temas sincronizados en {PATHS.theme_dir}")
        npm = common.npm()
        if npm and not _dry():
            common.run([npm, "--prefix", str(PATHS.opencode), "install"], timeout=900)
        elif not npm:
            warn("npm no disponible; se omite la instalacion de dependencias")
    finally:
        if ephemeral:
            common.rm(warm)
    log("[dry-run] sin cambios" if _dry() else "Sincronizado (pull publico)")
    return 0


def push() -> int:
    if not common.ssh_test("git@github.com"):
        warn("SSH GitHub falla. Ejecuta el paso de identidad")
        return 1
    warm, ephemeral = _repo()
    if ephemeral:
        warn("Sin checkout git local; push imposible")
        return 1
    if _dry():
        log("[dry-run] copiar config/opencode + config/theme, git add + commit + push")
        return 0
    try:
        for rel in PUBLIC_PATHS:
            _sync_path(rel, PATHS.opencode, warm / "config" / "opencode")
        _mirror(PATHS.theme_dir, warm / "config" / "theme")
        for junk in (warm / "config" / "opencode" / "service.json", warm / "config" / "opencode" / "node_modules"):
            common.rm(junk)
        adds = [f"config/opencode/{rel.rstrip('/')}" for rel in PUBLIC_PATHS] + ["config/theme"]
        common.run(["git", "-C", str(warm), "add", "--", *adds], timeout=120)
        if common.run(["git", "-C", str(warm), "diff", "--cached", "--quiet"]).returncode != 0:
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            common.run(["git", "-C", str(warm), "commit", "-m", f"sync: {stamp}"], timeout=120)
        if common.run(["git", "-C", str(warm), "push"], timeout=300).returncode != 0:
            warn("No se pudo subir al repo publico")
            return 1
    finally:
        if ephemeral:
            common.rm(warm)
    log("Sincronizado (push publico)")
    return 0


def _block(path: Path, header: str, footer: str) -> str:
    return common.block_body(path, header, footer)


def _startup_ok(path: Path, header: str, footer: str, needle: str) -> bool:
    body = _block(path, header, footer)
    return bool(body) and needle in body


def doctor() -> int:
    ok = warns = 0

    def good(message: str) -> None:
        nonlocal ok
        ok += 1
        log(f"OK: {message}")

    def bad(message: str) -> None:
        nonlocal warns
        warns += 1
        warn(message)

    for label, binary in (
        ("opencode", "opencode"),
        ("herdr", "herdr"),
        ("node", "node"),
        ("npm", "npm"),
        ("nvim", "nvim"),
    ):
        found = common.which(binary)
        good(f"{label} {found}") if found else bad(f"{label} no instalado")

    envfile = PATHS.env_file
    good("PATH persistente presente") if envfile.is_file() else bad("sin env file (relanza 'Persistencia')")
    if _startup_ok(PATHS.home / ".bashrc", packages.ENV_HEADER, packages.ENV_FOOTER, str(envfile)):
        good(".bashrc carga el env file")
    else:
        bad(".bashrc sin bloque dotfiles-env efectivo")
    if _startup_ok(PATHS.home / ".profile", packages.PROFILE_HEADER, packages.PROFILE_FOOTER, str(envfile)):
        good(".profile carga el entorno")
    else:
        bad(".profile sin bloque dotfiles-profile efectivo")
    if _startup_ok(PATHS.home / ".bash_profile", packages.BASH_PROFILE_HEADER, packages.BASH_PROFILE_FOOTER, ".bashrc"):
        good(".bash_profile carga .bashrc")
    else:
        bad(".bash_profile no carga .bashrc")

    tokens = {}
    try:
        tokens, _ = theme.load()
    except RuntimeError as exc:
        bad(str(exc))
    if common.have("fc-match") and tokens:
        _rc, out = common.run_capture(["fc-match", tokens["THEME_FONT_FAMILY"]])
        if tokens["THEME_FONT_FAMILY"].lower() in out.lower():
            good(f"fuente {tokens['THEME_FONT_FAMILY']} instalada")
        else:
            bad(f"fuente {tokens['THEME_FONT_FAMILY']} no instalada")
    if PATHS.manifest.is_file():
        try:
            applied = common.read_json(PATHS.manifest).get("nerd_version")
        except (OSError, ValueError):
            applied = None
        if tokens and applied == tokens.get("THEME_NERD_VERSION"):
            good(f"tema {tokens.get('THEME_NAME')} / Nerd Font {applied} (pin)")
        else:
            bad(f"theme.json con Nerd Font {applied or '?'}; relanza el paso Tema")
    else:
        bad("sin theme.json (relanza el paso Tema)")

    personal = PATHS.ssh_dir / "id_ed25519_personal"
    if personal.is_file():
        mode = common.file_mode(personal)
        good("clave SSH personal 0600") if mode == 0o600 else bad(f"clave personal con permisos {mode:o}")
    else:
        bad("sin ~/.ssh/id_ed25519_personal")
    ssh_config = PATHS.ssh_dir / "config"
    if ssh_config.is_file():
        body = _block(ssh_config, "# >>> dotfiles-managed (setup-git-identity) - no editar entre los marcadores", "# <<< dotfiles-managed")
        good("seccion SSH gestionada") if body else bad("~/.ssh/config sin seccion gestionada")
    if PATHS.gitconfig.is_file():
        body = _block(PATHS.gitconfig, "# >>> dotfiles-gitconfig (setup-git-identity) - no editar", "# <<< dotfiles-gitconfig")
        good("~/.gitconfig usa bloque gestionado") if body else bad("~/.gitconfig sin bloque gestionado")

    try:
        manifest = common.read_json(PATHS.accounts)
    except (OSError, ValueError):
        manifest = {}
    if manifest:
        good(f"manifiesto de cuentas git ({len(manifest.get('accounts', []))} espacios)")
        for account in manifest.get("accounts", []):
            slug = account.get("slug", "")
            key = PATHS.ssh_dir / f"id_ed25519_{slug}"
            good(f"clave {account.get('espacio')} presente") if key.is_file() else bad(f"sin clave para {account.get('espacio')}")
            if Path(str(account.get("folder", ""))).is_dir():
                good(f"carpeta {account.get('folder')} presente")
            else:
                bad(f"carpeta {account.get('folder')} no existe")
            if f"gitdir:{Path(str(account.get('folder', ''))).as_posix()}/" in _block(
                PATHS.gitconfig, "# >>> dotfiles-gitconfig (setup-git-identity) - no editar", "# <<< dotfiles-gitconfig"
            ):
                good(f"includeIf de {account.get('espacio')} activo")
            else:
                bad(f"sin includeIf para {account.get('espacio')}")
    else:
        bad("sin manifiesto de cuentas git (relanza el paso de identidad)")

    for label in ("graphify", "security-audit"):
        try:
            want = json.loads((PATHS.repo / "config" / "opencode" / "skills" / label / "VERSION.json").read_text()).get("upstream_ref", "")
            have = json.loads((PATHS.opencode / "skills" / label / "VERSION.json").read_text()).get("upstream_ref", "")
        except (OSError, ValueError):
            bad(f"skill {label} sin VERSION.json instalado")
            continue
        good(f"skill {label} ({want})") if want == have else bad(f"skill {label} instalada {have or '?'}, repo {want}")

    print(f"Resumen: {ok} OK, {warns} avisos", flush=True)
    return 0 if warns == 0 else 1
