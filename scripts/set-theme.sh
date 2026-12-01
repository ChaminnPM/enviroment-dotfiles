#!/usr/bin/env bash
# set-theme.sh - cambio rapido de tema del entorno (WSL/Linux + Windows nativo).
#
# Uso:
#   set-theme <nombre>       aplica el tema (config/theme/<nombre>.env)
#   set-theme --list         lista temas con swatch truecolor
#   set-theme --no-windows   fuerza solo-WSL (sin tocar /mnt/c ni powershell.exe)
#   set-theme --no-reload    no recarga en vivo tmux/herdr al terminar
#   set-theme --dry-run      imprime que tocara, no escribe nada
#
# Orden de escritura (plan quick-theme-switch §5): validacion -> linea
# THEME_ENV_FILE en ~/.bashrc -> apply-theme.sh (todas las capas WSL: alacritty,
# bashrc, git, lazygit, herdr, nvim, tmux, fastfetch, yazi, btop, cli.json WSL,
# manifiesto) -> cli.json x3 -> interop Windows (copia .env + registro +
# apply-theme.ps1) -> resumen. Ningun paso posterior aborta a los anteriores;
# 1-2 son fatales. Al terminar recarga en vivo lo automatizable (tmux
# source-file, herdr server reload-config) salvo --no-reload; el resto se
# lista en la tabla como accion manual.
set -euo pipefail

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
OPENCODE_DIR="${OPENCODE_DIR:-$HOME/.config/opencode}"
export REPO_DIR OPENCODE_DIR

# shellcheck source=lib/theme.sh
source "$REPO_DIR/scripts/lib/theme.sh"
# shellcheck source=lib/dotfiles.sh
source "$REPO_DIR/scripts/lib/dotfiles.sh"

usage() {
  cat <<'HELP'
Uso: set-theme [--list|--dry-run|--no-windows|--no-reload] [<tema>]

  <tema>         nombre de config/theme/<tema>.env
  --list         lista los temas disponibles con vista de color
  --no-windows   no toca /mnt/c ni lanza powershell.exe
  --no-reload    no recarga en vivo tmux/herdr (solo imprime la tabla)
  --dry-run      muestra que haria sin escribir
HELP
}


swatch() {
  local h="${2#\#}" r g b
  r="${h:0:2}"; g="${h:2:2}"; b="${h:4:2}"
  printf '\e[48;2;%d;%d;%dm  \e[0m' "0x$r" "0x$g" "0x$b"
}

list_themes() {
  local active f n bg fg colors c
  active="$(theme_default_name)"
  for n in $(theme_available_names); do
    f="$(ls "$REPO_DIR/config/theme/$n.env" 2>/dev/null || \
         ls "$HOME/.config/enviroment-dotfiles/theme/$n.env" 2>/dev/null || \
         ls "$OPENCODE_DIR/theme/$n.env" 2>/dev/null || true)"
    [ -n "$f" ] || continue
    bg="$(grep -m1 '^THEME_BG=' "$f" | cut -d= -f2- | tr -d "\"'")"
    fg="$(grep -m1 '^THEME_FG=' "$f" | cut -d= -f2- | tr -d "\"'")"
    colors="$(grep -E '^THEME_(GREEN|YELLOW|PINK|CYAN)=' "$f" | cut -d= -f2- | tr -d "\"'")"
    if [ "${TERM:-}" = "dumb" ] || [ -n "${NO_COLOR:-}" ]; then
      [ "$n" = "$active" ] && printf '%s (activo)\n' "$n" || printf '%s\n' "$n"
      continue
    fi
    printf '%s ' "$n"
    [ "$n" = "$active" ] && printf '(activo) '
    swatch bg "$bg"; swatch fg "$fg"
    for c in $colors; do swatch c "$c"; done
    printf '  %s/%s\n' "$bg" "$fg"
  done
}

set_theme_line_bashrc() {
  # Reescribe (o inserta) la linea export THEME_ENV_FILE= de ~/.bashrc.
  local rc="$HOME/.bashrc" line="export THEME_ENV_FILE=\"$THEME_ENV_FILE\""
  [ -f "$rc" ] || : > "$rc"
  dotfiles_backup "$rc" || return 1
  if grep -q '^export THEME_ENV_FILE=' "$rc"; then
    sed -i "s|^export THEME_ENV_FILE=.*|$line|" "$rc"
  elif grep -qF '# >>> dotfiles-theme (apply-theme.sh)' "$rc"; then
    awk -v line="$line" '!done && /^# >>> dotfiles-theme \(apply-theme\.sh\)/ { print line; done=1 } { print }' \
      "$rc" > "$rc.set-theme.tmp" && mv "$rc.set-theme.tmp" "$rc"
  else
    printf '%s\n' "$line" >> "$rc"
  fi
}

# Escribe theme.name en un cli.json (merge python3, backup, nunca JSON roto).
set_cli_theme() {
  local cli="$1"
  [ -f "$cli" ] || { printf '##log %s no existe; omitido\n' "$cli"; return 0; }
  command -v python3 >/dev/null 2>&1 || { printf '##warn python3 no disponible; %s sin tocar\n' "$cli"; return 0; }
  dotfiles_backup "$cli" || return 0
  if python3 - "$cli" "$THEME_NAME_RESOLVED" <<'PY'
import json, os, sys
path, name = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as f:
    data = json.load(f)
theme = data.get("theme")
if not isinstance(theme, dict):
    theme = {}
    data["theme"] = theme
theme["name"] = name
theme.setdefault("mode", "dark")
tmp = path + ".dotfiles.tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
    f.write("\n")
os.replace(tmp, path)
PY
  then
    printf '##log cli.json: theme.name=%s (%s)\n' "$THEME_NAME_RESOLVED" "$cli"
  else
    rm -f "$cli.dotfiles.tmp" 2>/dev/null || true
    printf '##warn No se pudo editar %s (JSON invalido); no se toco\n' "$cli"
  fi
  return 0
}

MODE="apply"
NAME=""
NO_WINDOWS="${DOTFILES_SET_THEME_NO_WINDOWS:-0}"
NO_RELOAD=0
while [ $# -gt 0 ]; do
  case "$1" in
    --list) MODE="list" ;;
    --dry-run) MODE="dry-run" ;;
    --no-windows) NO_WINDOWS=1 ;;
    --no-reload) NO_RELOAD=1 ;;
    -h|--help) usage; exit 0 ;;
    -*) printf 'Opcion desconocida: %s\n' "$1" >&2; usage >&2; exit 1 ;;
    *) NAME="$1" ;;
  esac
  shift
done

if [ "$MODE" = "list" ]; then
  list_themes
  exit 0
fi

# --- 1. validacion (fatal) ---------------------------------------------------
[ -n "$NAME" ] || { usage >&2; exit 1; }
if ! theme_valid_name "$NAME"; then
  printf 'ERROR: tema %s no existe. Disponibles: %s\n' "$NAME" "$(theme_available_names | paste -sd, - | tr -d '\n')" >&2
  exit 1
fi
ENV_FILE="$REPO_DIR/config/theme/$NAME.env"
THEME_NAME_RESOLVED="$NAME"
# coherencia THEME_NAME vs filename (warn, no fatal)
if [ -f "$ENV_FILE" ] && ! grep -q "^THEME_NAME=$NAME" "$ENV_FILE"; then
  printf '##warn config/theme/%s.env no declara THEME_NAME=%s\n' "$NAME" "$NAME"
fi

export THEME_ENV_FILE="$ENV_FILE"

if [ "$MODE" = "dry-run" ]; then
  printf 'dry-run (no se escribe nada):\n'
  printf '  ~/.bashrc: export THEME_ENV_FILE="%s"\n' "$ENV_FILE"
  printf '  bash %s/scripts/apply-theme.sh  (alacritty, bashrc, git, lazygit, herdr, nvim, tmux, fastfetch, yazi, btop, cli.json, manifiesto)\n' "$REPO_DIR"
  printf '  cli.json x3: theme.name=%s\n' "$NAME"
  if [ "$NO_WINDOWS" != "1" ]; then
    printf '  Windows: copia del .env + registro THEME_ENV_FILE + apply-theme.ps1 (interop)\n'
  fi
  printf '  recarga en vivo (salvo --no-reload): tmux source-file + herdr reload-config\n'
  exit 0
fi

# --- 2. persistir la seleccion en ~/.bashrc ----------------------------------
set_theme_line_bashrc
printf '##log ~/.bashrc: THEME_ENV_FILE -> %s\n' "$NAME"

# --- 3. reaplicar capas WSL ---------------------------------------------------
if ! bash "$REPO_DIR/scripts/apply-theme.sh"; then
  printf '##warn apply-theme.sh termino con error; las capas anteriores quedaron aplicadas\n'
fi

# --- 4. OpenCode cli.json x3 --------------------------------------------------
# La copia del repo se toca a proposito: si no, sync-dotfiles pull revertiria
# el cambio en las otras dos.
set_cli_theme "$REPO_DIR/config/opencode/cli.json"
set_cli_theme "$OPENCODE_DIR/cli.json"

# --- 5. Windows nativo (interop, nunca fatal) ---------------------------------
WIN_SKIP=""
if [ "$NO_WINDOWS" = "1" ]; then
  WIN_SKIP="omitido (--no-windows)"
elif ! command -v powershell.exe >/dev/null 2>&1; then
  WIN_SKIP="powershell.exe no disponible"
else
  WIN_USER="$(theme_windows_user_dir 2>/dev/null || true)"
  if [ -z "$WIN_USER" ] || [ ! -w "$WIN_USER" ]; then
    WIN_SKIP="/mnt/c no montado o sin permisos"
  fi
fi
if [ -n "$WIN_SKIP" ]; then
  printf '##log Windows: %s\n' "$WIN_SKIP"
else
  # Tercera copia de cli.json (plan quick-theme-switch paso 5).
  if [ -f "$WIN_USER/.config/opencode/cli.json" ]; then
    set_cli_theme "$WIN_USER/.config/opencode/cli.json"
  fi
  WIN_THEME_DIR="$WIN_USER/.config/enviroment-dotfiles/theme"
  if mkdir -p "$WIN_THEME_DIR" 2>/dev/null && cp -f "$ENV_FILE" "$WIN_THEME_DIR/" 2>/dev/null; then
    printf '##log Windows: %s copiado a %s\n' "$NAME.env" "$WIN_THEME_DIR"
  else
    printf '##warn Windows: no se pudo copiar el .env al destino sincronizado\n'
  fi
  WIN_ENV_PATH="$(wslpath -w "$WIN_THEME_DIR/$NAME.env" 2>/dev/null || true)"
  [ -n "$WIN_ENV_PATH" ] || WIN_ENV_PATH="C:\\Users\\$(basename "$WIN_USER")\\.config\\enviroment-dotfiles\\theme\\$NAME.env"
  if powershell.exe -NoProfile -Command \
       "[Environment]::SetEnvironmentVariable('THEME_ENV_FILE', '$WIN_ENV_PATH', 'User')" >/dev/null 2>&1; then
    printf '##log Windows: registro User THEME_ENV_FILE -> %s\n' "$WIN_ENV_PATH"
  else
    printf '##warn Windows: no se pudo escribir el registro User THEME_ENV_FILE\n'
  fi
  if powershell.exe -NoProfile -Command "Get-Process WindowsTerminal -ErrorAction SilentlyContinue" 2>/dev/null |
     grep -qi WindowsTerminal; then
    printf '##log Windows: WT esta corriendo; aplica los colores en vivo y evita guardar ajustes desde la UI hasta cerrarlo\n'
  fi
  PS_SCRIPT="$(wslpath -w "$REPO_DIR/scripts/apply-theme.ps1" 2>/dev/null || true)"
  PS_REPO="$(wslpath -w "$REPO_DIR" 2>/dev/null || true)"
  if [ -n "$PS_SCRIPT" ] && [ -n "$PS_REPO" ]; then
    out=""
    # OJO: powershell.exe 5.1 sale con rc=0 incluso cuando el -File no existe
    # ("El argumento ... para el parámetro -File no existe"): el rc solo no
    # prueba nada. Se exige ademas la linea final de apply-theme.ps1.
    # -ThemeEnvFile es obligatorio aqui: el hijo interop no hereda el env de
    # esta sesion (lo congela la instancia WSL) y resolveria el registro viejo.
    out="$(powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$PS_SCRIPT" -RepoDir "$PS_REPO" -ThemeEnvFile "$WIN_ENV_PATH" 2>&1)"
    rc=$?
    while IFS= read -r line; do
      [ -n "$line" ] && printf '  | %s\n' "$line"
    done <<< "$out"
    if [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'Tema .* aplicado'; then
      printf '##log Windows: apply-theme.ps1 OK\n'
    else
      printf '##warn Windows: apply-theme.ps1 no confirmo exito (rc=%s). Capa WSL ya aplicada; relanza a mano en Windows:\n' "$rc"
      printf '##warn   powershell -NoProfile -ExecutionPolicy Bypass -File "%s\\scripts\\apply-theme.ps1" -RepoDir "%s"\n' "$PS_REPO" "$PS_REPO"
    fi
  else
    printf '##warn Windows: wslpath no resuelvio rutas; corre apply-theme.ps1 manualmente en Windows\n'
  fi
fi

# --- 6. recarga en vivo de lo mecanicamente recargable ------------------------
# bashrc: si quien llamo es la FUNCION set-theme del bloque gestionado, esta
# re-fuenteara el bloque al volver (la variable lo delata); el script a secas
# (llamado no-interactivo o por el wrapper de PATH) no puede tocar la shell
# del llamante y sigue pidiendo source.
RELOAD_BASHRC="source ~/.bashrc o terminal nueva (no automatizable desde aqui)"
[ -n "${DOTFILES_SET_THEME_VIA_FUNCTION:-}" ] && \
  RELOAD_BASHRC='✔ recargado (re-source del bloque por la funcion set-theme)'
RELOAD_TMUX=""
RELOAD_HERDR=""

reload_live() {
  local conf="$HOME/.config/tmux/dotfiles-theme.conf" hout hrc
  # shortcut: source-file llega solo al servidor del socket por defecto (o al
  # de $TMUX si se esta dentro); servidores con -S/-L alternativos quedan sin
  # recargar. Si hace falta: tmux -L <sock> source-file <conf> a mano.
  if ! command -v tmux >/dev/null 2>&1; then
    RELOAD_TMUX="tmux no instalado"
  elif ! tmux ls >/dev/null 2>&1; then
    RELOAD_TMUX="sin servidor tmux corriendo (nada que recargar)"
  elif [ -f "$conf" ] && tmux source-file "$conf" 2>/dev/null; then
    tmux refresh-client -S 2>/dev/null || true
    RELOAD_TMUX='✔ recargado (tmux source-file)'
  else
    RELOAD_TMUX='✗ fallo; a mano: tmux source-file '"$conf"
    printf '##warn tmux: no se pudo hacer source-file de %s\n' "$conf"
  fi

  if ! command -v herdr >/dev/null 2>&1; then
    RELOAD_HERDR="herdr no instalado"
  elif ! herdr status server >/dev/null 2>&1; then
    RELOAD_HERDR="sin servidor herdr corriendo (nada que recargar)"
  else
    hrc=0
    hout="$(herdr server reload-config 2>&1)" || hrc=$?
    if [ "$hrc" -eq 0 ]; then
      RELOAD_HERDR='✔ recargado (herdr server reload-config)'
    else
      # Nunca aborta: el config ya esta escrito en disco; la recarga es extra.
      RELOAD_HERDR='✗ fallo; a mano: herdr server reload-config'
      printf '##warn herdr: reload-config fallo (rc=%s): %s\n' "$hrc" "${hout:-sin salida}"
    fi
  fi
}

if [ "$NO_RELOAD" = "1" ]; then
  RELOAD_TMUX="omitida (--no-reload)"
  RELOAD_HERDR="omitida (--no-reload)"
else
  reload_live
fi

# --- 7. resumen de recargas ---------------------------------------------------
cat <<SUMMARY

Tema '$NAME' aplicado. Estado de las recargas:
  | Capa                        | Recarga                                                       |
  | bashrc (bat/eza/fzf/ls)     | $RELOAD_BASHRC                              |
  | tmux                        | $RELOAD_TMUX                                                |
  | herdr                       | $RELOAD_HERDR                                               |
  | git delta/diff              | inmediato                                                   |
  | Windows Terminal            | en vivo si WT corre (aplica settings.json solo); si no, ventana nueva |
  | Alacritty                   | ventana nueva (no automatizable: sin API de reload)         |
  | lazygit / nvim / btop / yazi| reiniciar la app (no automatizable: sin reload en caliente) |
  | opencode                    | reiniciar la sesion TUI (cli.json ya consistente)           |
  | fastfetch                   | proxima ejecucion de fastfetch                              |
  | perfil PS / oh-my-posh      | consola nueva de PowerShell (o Set-Theme <tema> si el perfil ya tiene la funcion) |
SUMMARY
