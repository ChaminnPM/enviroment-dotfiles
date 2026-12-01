#!/usr/bin/env bash
# theme-doctor.sh - auditoria de deriva de tema en la maquina viva.
#
# Dado el tema activo (resuelto como theme.sh: env -> manifiesto -> default),
# busca los hex de TODOS los config/theme/*.env en los archivos de config que
# apply-theme gesta (WSL y, si /mnt/c esta accesible, las copias Windows) y
# lista los que pertenecen a un tema NO activo o no a ninguno (hardcodeados
# huerfanos).
#
#   bash tests/theme-doctor.sh [<tema>]   exit 0 = limpio, 1 = deriva, 2 = error
#
# Excepciones documentadas:
#   - tmux/tmux.conf: sus hex viejos quedan pisados por el source-file de
#     dotfiles-theme.conf; no se reportan si ese source existe.
#   - archivos llamados como un tema (themes/jade-crane-dark.theme,
#     opencode/themes/*.json): activos por-tema; solo esa herramienta los lee
#     cuando ese tema esta activo y llevan mezclas derivadas del .env.
#   - *.bak* / node_modules / logs: no son config viva.
set -uo pipefail

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
OPENCODE_DIR="${OPENCODE_DIR:-$HOME/.config/opencode}"
export REPO_DIR OPENCODE_DIR
# shellcheck source=../scripts/lib/theme.sh
source "$REPO_DIR/scripts/lib/theme.sh"

if [ -n "${1:-}" ]; then
  [ -f "$REPO_DIR/config/theme/$1.env" ] || { printf 'tema desconocido: %s\n' "$1" >&2; exit 2; }
  export THEME_ENV_FILE="$REPO_DIR/config/theme/$1.env"
fi
theme_load_env || { printf '##error no se pudo resolver el tema activo\n' >&2; exit 2; }
ACTIVE="$THEME_NAME"

# --- paletas por tema ---------------------------------------------------------
declare -A HEX_THEMES
THEME_NAMES=""
for dir in "$REPO_DIR/config/theme" "${OPENCODE_DIR}/theme" \
           "$HOME/.config/enviroment-dotfiles/theme"; do
  [ -d "$dir" ] || continue
  for f in "$dir"/*.env; do
    [ -f "$f" ] || continue
    n="$(basename "$f" .env)"
    case " $THEME_NAMES " in *" $n "*) continue ;; esac
    THEME_NAMES="$THEME_NAMES $n"
    while IFS= read -r h; do
      HEX_THEMES["$h"]="${HEX_THEMES[$h]:-} $n"
    done < <(grep -oiE '#[0-9a-fA-F]{6}' "$f" | tr 'A-F' 'a-f' | sort -u)
  done
done

# --- archivos a auditar -------------------------------------------------------
add_file() {
  local f="$1" b
  [ -f "$f" ] || return 0
  case "$(basename "$f")" in *.bak*|*.tmp|*.log) return 0 ;; esac
  # archivos llamados como un tema (themes/jade-crane-dark.theme,
  # opencode/themes/dracula.json, ...): son activos por-tema con mezclas
  # derivadas que no figuran en el .env; nunca se audan.
  b="$(basename "$f")"
  b="${b%%.*}"
  case " $THEME_NAMES " in
    *" $b "*) return 0 ;;
  esac
  SCAN_FILES+=("$f")
}

SCAN_FILES=()
wdir="$(theme_windows_user_dir 2>/dev/null || true)"
for root in "$HOME/.config" "${wdir:+$wdir/.config}"; do
  [ -n "$root" ] && [ -d "$root" ] || continue
  add_file "$root/tmux/dotfiles-theme.conf"
  add_file "$root/fastfetch/config.jsonc"
  add_file "$root/yazi/theme.toml"
  add_file "$root/btop/btop.conf"
  for f in "$root"/btop/themes/*.theme; do add_file "$f"; done
  add_file "$root/lazygit/config.yml"
  add_file "$root/herdr/config.toml"
  add_file "$root/alacritty/alacritty.toml"
  add_file "$root/opencode/cli.json"
  for f in "$root"/opencode/themes/*.json; do add_file "$f"; done
  for f in "$root"/git/*.gitconfig; do add_file "$f"; done
  for f in "$root"/nvim/lua/plugins/*.lua; do add_file "$f"; done
  # tmux.conf con excepcion de source-file (los hex viejos quedan pisados).
  if [ -f "$root/tmux/tmux.conf" ]; then
    if [ -f "$root/tmux/dotfiles-theme.conf" ] &&
       grep -qF 'dotfiles-theme.conf' "$root/tmux/tmux.conf"; then
      :
    else
      add_file "$root/tmux/tmux.conf"
    fi
  fi
done
# lazygit y alacritty nativos de Windows viven en %AppData%, no en .config.
# (docs alacritty 0.17: en Windows SOLO se lee %APPDATA%\alacritty\alacritty.toml;
# la ruta .config/alacritty del bucle de arriba es la copia WSL.)
add_file "${wdir:+$wdir/AppData/Roaming/lazygit/config.yml}"
add_file "${wdir:+$wdir/AppData/Roaming/alacritty/alacritty.toml}"
# Perfiles de PowerShell: apply-theme.ps1 escribe la paleta (THEME_BG/FG/PSReadLine)
# en el bloque gestionado de los dos profile.ps1. Era la capa Windows sin auditar:
# la deriva 2026-11-30 vivia ahi (y en alacritty) sin que nadie la viera.
# El settings.json de Windows Terminal NO se escanea: es propiedad del usuario y
# puede contener esquemas de otros temas legitos (falsos positivos); la capa WT ya
# se verifica sola con el round-trip de Set-DotfilesWindowsTerminalTheme.
if [ -n "$wdir" ]; then
  for pf in "$wdir/Documents/PowerShell/profile.ps1" \
            "$wdir/Documents/WindowsPowerShell/profile.ps1"; do
    add_file "$pf"
  done
fi

# --- auditoria ----------------------------------------------------------------
ROWS=""
for f in "${SCAN_FILES[@]}"; do
  # btop.conf: el color_theme debe apuntar al tema activo (no hay hex alli).
  case "$f" in
    */btop.conf)
      ct="$(sed -n 's/^\(color_theme\)[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\2/p' "$f" | head -n1)"
      if [ -n "$ct" ] && [ "$ct" != "$ACTIVE" ]; then
        ROWS+="${f//$HOME/~}"$'\t'"color_theme=\"$ct\""$'\t'"tema inactivo"$'\n'
      fi
      ;;
  esac
  while IFS= read -r h; do
    owners="${HEX_THEMES[$h]:-}"
    case " $owners " in *" $ACTIVE "*) continue ;; esac
    if [ -n "$owners" ]; then
      ROWS+="${f//$HOME/~}"$'\t'"$h"$'\t'"tema$owners"$'\n'
    else
      ROWS+="${f//$HOME/~}"$'\t'"$h"$'\t'"huerfano (en ningun .env)"$'\n'
    fi
  done < <(grep -oiE '#[0-9a-fA-F]{6}' "$f" 2>/dev/null | tr 'A-F' 'a-f' | sort -u)
done

if [ -n "$ROWS" ]; then
  printf 'Deriva de tema (activo: %s)\n' "$ACTIVE"
  printf 'archivo\thex\tpertenece a\n'
  printf '%s' "$ROWS"
  exit 1
fi
printf 'theme-doctor: limpio (tema activo %s, %s archivos auditados)\n' \
  "$ACTIVE" "${#SCAN_FILES[@]}"
exit 0
