#!/usr/bin/env bash
# apply-theme.sh - aplica el tema canonico (config/theme/*.env) a
# todas las herramientas instaladas. Nunca sobrescribe configuracion de usuario
# que no este marcada como generada/gestionada por estos scripts.
set -euo pipefail

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
OPENCODE_DIR="${OPENCODE_DIR:-$HOME/.config/opencode}"
export REPO_DIR OPENCODE_DIR

# shellcheck source=lib/theme.sh
source "$REPO_DIR/scripts/lib/theme.sh"
# shellcheck source=lib/dotfiles.sh
source "$REPO_DIR/scripts/lib/dotfiles.sh"

theme_load_env || exit 1
DOTFILES_ENV="$(theme_detect_env)"
export DOTFILES_ENV

MODE="all"
case "${1:-}" in
  --alacritty) MODE="alacritty" ;;
  --all|"") MODE="all" ;;
  *) printf 'Uso: %s [--alacritty|--all]\n' "$0" >&2; exit 1 ;;
esac

header='# >>> dotfiles-theme (apply-theme.sh) - no editar'
footer='# <<< dotfiles-theme'

# --- Alacritty -------------------------------------------------------------
apply_alacritty() {
  local out="$HOME/.config/alacritty/alacritty.toml"
  if ! command -v alacritty >/dev/null 2>&1; then
    # Sin binario en PATH: se omite solo si no hay config generada previa. Si la
    # hay, se refresca: en WSL el alacritty que corre suele ser el de Windows
    # y esta config quedaba atras en el tema anterior entre cambios de tema.
    [ -f "$out" ] || { printf '##log Alacritty no detectado; paso omitido\n'; return 0; }
  else
    local ver major minor
    ver="$(alacritty --version 2>/dev/null | sed -n 's/^Alacritty \([0-9][0-9.]*\).*/\1/p')"
    major="${ver%%.*}"
    minor="${ver#*.}"
    minor="${minor%%.*}"
    if [ "${major:-0}" -lt 0 ] || { [ "${major:-0}" -eq 0 ] && [ "${minor:-0}" -lt 13 ]; }; then
      printf '##warn Alacritty %s detectado; la config TOML requiere >= 0.13\n' "${ver:-?}"
      return 0
    fi
  fi

  if [ -f "$out" ] && ! grep -qF 'Generado por scripts/apply-theme.sh' "$out" 2>/dev/null; then
    printf '##log Existe config de Alacritty no gestionada en %s; no se sobrescribe\n' "$out"
    return 0
  fi

  if [ "$DOTFILES_ENV" = "windows-wsl" ]; then
    export THEME_WSL_WORKDIR="${THEME_WSL_WORKDIR:-C:\\Users\\$USER}"
    export THEME_WSL_DISTRO="${THEME_WSL_DISTRO:-Debian}"
    export THEME_WSL_HOME="${THEME_WSL_HOME:-$HOME}"
  fi

  local tmp overlay mode
  tmp="$(mktemp)"
  overlay="$REPO_DIR/config/alacritty/linux.toml.tpl"
  [ "$DOTFILES_ENV" = "windows-wsl" ] && overlay="$REPO_DIR/config/alacritty/windows-wsl.toml.tpl"

  theme_render_toml "$REPO_DIR/config/alacritty/common.toml.tpl" "$tmp"
  theme_render_toml "$overlay" - >> "$tmp"
  dotfiles_backup "$out" || return 1
  mode="$(dotfiles_file_mode "$out")"
  mkdir -p "$(dirname "$out")"
  dotfiles_atomic_write "$out" "$mode" < "$tmp"
  rm -f "$tmp"
  export THEME_LAYER_ALACRITTY="$out"
  printf '##log Config de Alacritty aplicada (%s, tema %s)\n' "$DOTFILES_ENV" "$THEME_NAME"
}

# --- shell (~/.bashrc) -----------------------------------------------------
apply_shell() {
  local rc="$HOME/.bashrc" tmp mode
  if [ ! -f "$rc" ]; then
    mkdir -p "$(dirname "$rc")"
    : > "$rc"
    chmod 644 "$rc" 2>/dev/null || true
  fi
  dotfiles_backup "$rc" || return 1
  mode="$(dotfiles_file_mode "$rc")"
  tmp="$(mktemp)"

  {
    # Solo el cuerpo: dotfiles_managed_block agrega los marcadores.
    # Los tokens no contienen comillas simples; se escriben entrecomillados
    # para que el snippet sea legible (printf %q generaba escapes innecesarios).
    printf "export THEME_NAME='%s'\n" "$THEME_NAME"
    # Persistencia de la eleccion: theme_env_file() y theme_default_name() leen
    # esta linea en las proximas ejecuciones (instalador, set-theme, sync).
    printf "export THEME_ENV_FILE='%s'\n" "$(theme_env_file)"
    printf "export THEME_BG='%s'\n" "$THEME_BG"
    printf "export THEME_FG='%s'\n" "$THEME_FG"
    printf "export BAT_THEME='%s'\n" "${THEME_BAT_THEME:-Dracula}"
    printf "export EXA_COLORS='%s'\n" "$THEME_EZA_COLORS"
    printf "export EZA_COLORS='%s'\n" "$THEME_EZA_COLORS"
    printf "export FZF_DEFAULT_OPTS='%s'\n" "$THEME_FZF_OPTS"
    local dircolors_file="$REPO_DIR/config/theme/${THEME_NAME}.dircolors"
    # shellcheck disable=SC2016
    if [ -f "$dircolors_file" ]; then
      printf "export THEME_DIRCOLORS_FILE='%s'\n" "$dircolors_file"
      printf '%s\n' 'if command -v dircolors >/dev/null 2>&1; then eval "$(dircolors -b "$THEME_DIRCOLORS_FILE")"; fi'
    else
      printf '%s\n' 'if command -v dircolors >/dev/null 2>&1; then eval "$(dircolors -b)"; fi'
    fi
    # set-theme como funcion: en bash interactivo pisa al wrapper de
    # ~/.local/bin y, tras aplicar el tema, re-fuentea SOLO el bloque
    # gestionado (no todo ~/.bashrc) para que el cambio se vea sin terminal
    # nueva. El sed ancla el cierre en "^# <<<": el texto de esta misma
    # funcion menciona los marcadores y cortaria el rango si no anclara.
    printf 'set-theme() {\n'
    printf '  DOTFILES_SET_THEME_VIA_FUNCTION=1 bash "%s/scripts/set-theme.sh" "$@" &&\n' "$REPO_DIR"
    printf '  source <(sed -n "/^# >>> dotfiles-theme/,/^# <<</p" "$HOME/.bashrc")\n'
    printf '}\n'
  } > "$tmp"

  if ! dotfiles_managed_block "$rc" "$header" "$footer" append "$mode" < "$tmp"; then
    rm -f "$tmp"
    printf '##warn ~/.bashrc tiene un bloque de tema incompleto; no se modifico\n'
    return 1
  fi
  rm -f "$tmp"
  export THEME_LAYER_SHELL="$rc"
  printf '##log Paleta aplicada a ~/.bashrc (bat/eza/fzf/ls)\n'
}

# --- git (include que sobrevive a setup-git-identity.sh) -------------------
apply_git() {
  local dir="$HOME/.config/git" out tmp
  mkdir -p "$dir"
  out="$dir/theme.gitconfig"
  dotfiles_backup "$out" || return 1
  tmp="$(mktemp)"
  cat > "$tmp" <<EOF
# Generado por scripts/apply-theme.sh - tema $THEME_NAME. No editar a mano.
[color]
    ui = auto
[color "branch"]
    current = "$THEME_GREEN bold"
    local = "$THEME_PURPLE"
    remote = "$THEME_PINK"
    upstream = "$THEME_CYAN"
    plain = "$THEME_FG"
[color "diff"]
    meta = "$THEME_PURPLE bold"
    frag = "$THEME_CYAN"
    func = "$THEME_YELLOW"
    old = "$THEME_RED"
    new = "$THEME_GREEN"
    commit = "$THEME_YELLOW"
    whitespace = "$THEME_RED reverse"
[color "status"]
    added = "$THEME_GREEN"
    changed = "$THEME_YELLOW"
    untracked = "$THEME_PINK"
    branch = "$THEME_GREEN bold"
    nobranch = "$THEME_RED bold"
    localBranch = "$THEME_GREEN"
    remoteBranch = "$THEME_CYAN"
[color "decorate"]
    HEAD = "$THEME_CYAN bold"
    branch = "$THEME_GREEN bold"
    remoteBranch = "$THEME_PURPLE"
    tag = "$THEME_YELLOW bold"
    stash = "$THEME_PINK"
    grafted = "$THEME_RED bold"
[color "interactive"]
    prompt = "$THEME_CYAN bold"
    header = "$THEME_FG bold"
    help = "$THEME_COMMENT"
    error = "$THEME_RED bold"
[color "grep"]
    context = "$THEME_FG"
    filename = "$THEME_PURPLE"
    function = "$THEME_YELLOW"
    linenumber = "$THEME_COMMENT"
    match = "$THEME_GREEN bold"
    selected = "$THEME_FG"
    separator = "$THEME_COMMENT"
[diff]
    colorMoved = zebra
[delta]
    navigate = true
    dark = true
    syntax-theme = ansi
    line-numbers = true
    minus-style = "syntax $THEME_BG"
    minus-emph-style = "syntax $THEME_DIFF_DELETE_BG"
    plus-style = "syntax $THEME_BG"
    plus-emph-style = "syntax $THEME_DIFF_ADD_BG"
    line-numbers-minus-style = "$THEME_RED"
    line-numbers-plus-style = "$THEME_GREEN"
    line-numbers-zero-style = "$THEME_COMMENT"
    file-style = "$THEME_YELLOW bold"
    file-decoration-style = "$THEME_COMMENT ul"
    hunk-header-style = "file line-number syntax"
    hunk-header-decoration-style = "$THEME_COMMENT box"
EOF
  dotfiles_atomic_write "$out" 644 < "$tmp"
  rm -f "$tmp"
  export THEME_LAYER_GIT="$out"
  printf '##log Colores de git en %s\n' "$out"
}

# --- OpenCode: escribir el tema en el cli.json instalado -------------------
# Antes solo avisaba del mismatch; con el selector y set-theme la escritura es
# parte de aplicar el tema. Nunca crea el archivo si no existe y jamas escribe
# JSON que no parseo (se deja el original intacto).
# Capa gestionada "opencode": cli.json (theme.name/mode) + espejo de los
# themes/*.json del repo en las copias WSL y Windows (dracula.json,
# jade-crane-dark.json y osaka-jade.json pintan background.base =
# "transparent" para que OpenCode use el fondo real del terminal, como el
# theme "terminal" de herdr). Los theme JSON son estrictos (sin comentarios),
# asi que la marca "gestionado" es el propio repo: si el destino difiere, se
# respalda (dotfiles_backup) y se reescribe desde el repo.
_sync_opencode_themes() {
  local dir="$1" src="$REPO_DIR/config/opencode/themes" f d changed=0
  [ -d "$src" ] || return 0
  # Solo donde ya hay config OpenCode (el directorio base); themes/ se crea
  # si falta, porque opencode lo lee tal cual desde ~/.config/opencode/themes.
  if [ ! -d "${dir%/}" ]; then
    [ -d "$(dirname "${dir%/}")" ] || return 0
    mkdir -p "$dir" || return 0
  fi
  for f in "$src"/*.json; do
    [ -f "$f" ] || continue
    d="$dir/$(basename "$f")"
    cmp -s "$f" "$d" && continue
    dotfiles_backup "$d" || return 1
    cp -p "$f" "$d" || return 1
    changed=1
  done
  if [ "$changed" = "1" ]; then
    printf '##log OpenCode themes/*.json sincronizados (fondo transparente) en %s\n' "$dir"
  fi
  return 0
}

check_opencode() {
  local cli="$OPENCODE_DIR/cli.json"
  [ -f "$cli" ] || return 0
  _sync_opencode_themes "$OPENCODE_DIR/themes" || true
  local wdir wthemes
  wdir="$(theme_windows_user_dir 2>/dev/null || true)"
  wthemes="${wdir:+$wdir/.config/opencode/themes}"
  [ -n "$wthemes" ] && _sync_opencode_themes "$wthemes" || true
  export THEME_LAYER_OPENCODE="$cli"
  command -v python3 >/dev/null 2>&1 || {
    printf '##warn python3 no disponible; no se pudo actualizar %s\n' "$cli"
    return 0
  }
  local have
  have="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("theme",{}).get("name",""))' \
    "$cli" 2>/dev/null || true)"
  if [ "$have" = "$THEME_NAME" ]; then return 0; fi
  dotfiles_backup "$cli" || return 1
  if python3 - "$cli" "$THEME_NAME" <<'PY'
import json, os, sys
path, name = sys.argv[1], sys.argv[2]
with open(path, encoding="utf-8") as f:
    data = json.load(f)            # si no parsea, aborta sin tocar el archivo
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
    printf '##log OpenCode cli.json: theme.name=%s (respaldo en backups)\n' "$THEME_NAME"
  else
    rm -f "$cli.dotfiles.tmp" 2>/dev/null || true
    printf '##warn No se pudo editar %s (JSON invalido); no se toco\n' "$cli"
  fi
  return 0
}

# --- lazygit ---------------------------------------------------------------
# Capa generada (plan quick-theme-switch): mismo contrato que Alacritty, solo
# se sobrescribe si el archivo no existe o lleva el header "Generado por".
apply_lazygit() {
  local dir="$HOME/.config/lazygit" out tmp
  [ -d "$dir" ] || { printf '##log lazygit no detectado; paso omitido\n'; return 0; }
  out="$dir/config.yml"
  if [ -f "$out" ] && ! grep -qF 'Generado por scripts/apply-theme' "$out" 2>/dev/null; then
    printf '##warn %s no esta gestionado; no se sobrescribe (borralo para regenerarlo)\n' "$out"
    return 0
  fi
  tmp="$(mktemp)"
  theme_render_toml "$REPO_DIR/config/lazygit/config.yml.tpl" "$tmp" || { rm -f "$tmp"; return 1; }
  if grep -q '{{' "$tmp"; then
    rm -f "$tmp"
    printf '##warn Plantilla lazygit con tokens sin resolver; no se escribio\n'
    return 0
  fi
  dotfiles_backup "$out" || return 1
  dotfiles_atomic_write "$out" 644 < "$tmp"
  rm -f "$tmp"
  export THEME_LAYER_LAZYGIT="$out"
  printf '##log lazygit aplicado (tema %s)\n' "$THEME_NAME"
}

# --- herdr -----------------------------------------------------------------
# Solo el bloque [theme.custom] queda gestionado (marcas iguales que bashrc);
# el resto del TOML (keys, ui, sound) es del usuario. En la primera corrida
# absorbe un [theme.custom] suelto preexistente para no duplicarlo.
_apply_herdr_file() {
  local cfg="$1" tmp
  local h='# >>> dotfiles-theme (herdr) - no editar'
  local ftr='# <<< dotfiles-theme'
  if ! grep -qxF "$h" "$cfg"; then
    if grep -qF '[theme.custom]' "$cfg"; then
      dotfiles_backup "$cfg" || return 1
      local stripped
      stripped="$(mktemp)"
      awk '/^\[theme\.custom\][[:space:]]*$/ { skip = 1; next }
           skip && /^\[/ { skip = 0 }
           skip != 1 { print }' "$cfg" > "$stripped" || { rm -f "$stripped"; return 1; }
      cat "$stripped" > "$cfg"
      rm -f "$stripped"
    fi
  fi
  tmp="$(mktemp)"
  cat > "$tmp" <<EOF
# Bloque gestionado por apply-theme.sh (tema $THEME_NAME): el resto del
# archivo (keys, ui, sound) es tuyo.
[theme.custom]
accent = "$THEME_ACCENT"
# Fondos transparentes: el blur y el color real los aporta el terminal host.
panel_bg = "transparent"
sidebar_bg = "transparent"
active_row_bg = "transparent"
selection_bg = "transparent"
surface0 = "transparent"
surface1 = "transparent"
# surface_dim pinta separadores; mismo rol que el borde (darkBg3 en OpenCode).
surface_dim = "$THEME_BORDER"
overlay0 = "transparent"
overlay1 = "transparent"
mauve = "$THEME_PINK"
green = "$THEME_GREEN"
yellow = "$THEME_YELLOW"
red = "$THEME_RED"
peach = "$THEME_ORANGE"
EOF
  dotfiles_managed_block "$cfg" "$h" "$ftr" append "$(dotfiles_file_mode "$cfg")" < "$tmp"
  local rc=$?
  rm -f "$tmp"
  return $rc
}

apply_herdr() {
  local cfg="$HOME/.config/herdr/config.toml" applied=0
  if [ ! -e "$HOME/.config/herdr" ]; then
    printf '##log herdr no detectado; paso omitido\n'
    return 0
  fi
  export THEME_LAYER_HERDR="$cfg"
  if [ ! -f "$cfg" ]; then
    # Maquina con herdr instalado pero sin config: base minima con tema custom.
    printf '[theme]\nname = "custom"\nauto_switch = false\n' > "$cfg" 2>/dev/null || {
      printf '##warn No se pudo crear %s\n' "$cfg"
      return 0
    }
  fi
  if _apply_herdr_file "$cfg"; then
    applied=1
  else
    printf '##warn No se pudo aplicar el bloque de tema a %s\n' "$cfg"
  fi
  # Copia Windows (desde WSL): archivos de texto que WSL ya ve; aplica-theme.ps1
  # hace lo equivalente en la corrida nativa.
  local wdir wcfg
  wdir="$(theme_windows_user_dir 2>/dev/null || true)"
  wcfg="${wdir:+$wdir/.config/herdr/config.toml}"
  if [ -n "$wcfg" ] && [ -f "$wcfg" ] && [ -w "$wcfg" ]; then
    if _apply_herdr_file "$wcfg"; then
      printf '##log herdr aplicado (WSL + copia Windows)\n'
      return 0
    fi
    printf '##warn No se pudo aplicar el bloque de tema a la copia Windows %s\n' "$wcfg"
  fi
  [ "$applied" = "1" ] && printf '##log herdr aplicado (tema %s)\n' "$THEME_NAME"
  return 0
}

# --- nvim ------------------------------------------------------------------
# bamboo.lua generado desde config/nvim/bamboo.lua.tpl (plan quick-theme-switch
# v2). El colorscheme se llama "bamboo" siempre: la paleta swap bajo las
# mismas claves, sin tocar lazy.lua ni lualine.
_apply_nvim_file() {
  local out="$1" tmp
  if [ -f "$out" ] && ! grep -qF 'Generado por scripts/apply-theme' "$out" 2>/dev/null; then
    printf '##warn %s es manual; no se sobrescribe (borralo para generarlo desde la plantilla)\n' "$out"
    return 2
  fi
  tmp="$(mktemp)"
  theme_render_toml "$REPO_DIR/config/nvim/bamboo.lua.tpl" "$tmp" || { rm -f "$tmp"; return 1; }
  if grep -q '{{' "$tmp"; then
    rm -f "$tmp"
    printf '##warn Plantilla bamboo.lua con tokens sin resolver; no se escribio\n'
    return 2
  fi
  dotfiles_backup "$out" || { rm -f "$tmp"; return 1; }
  mkdir -p "$(dirname "$out")"
  dotfiles_atomic_write "$out" 644 < "$tmp"
  rm -f "$tmp"
  return 0
}

apply_nvim() {
  local dir="$HOME/.config/nvim" out
  [ -d "$dir" ] || { printf '##log nvim no detectado; paso omitido\n'; return 0; }
  out="$dir/lua/plugins/bamboo.lua"
  if [ -f "$out" ] && ! grep -qF 'Generado por scripts/apply-theme' "$out" 2>/dev/null; then
    printf '##warn %s es manual; no se sobrescribe (borralo para generarlo desde la plantilla)\n' "$out"
    return 0
  fi
  _apply_nvim_file "$out" || return 0
  export THEME_LAYER_NVIM="$out"
  printf '##log nvim bamboo.lua aplicado (tema %s)\n' "$THEME_NAME"
  local wdir wout
  wdir="$(theme_windows_user_dir 2>/dev/null || true)"
  wout="${wdir:+$wdir/.config/nvim/lua/plugins}"
  if [ -n "$wout" ] && [ -d "$wdir/.config/nvim" ] && [ -w "$wout" ]; then
    _apply_nvim_file "$wout/bamboo.lua" &&
      printf '##log bamboo.lua copiado a la config nvim de Windows\n'
  fi
  return 0
}

# --- capas generadas desde plantilla (helper comun) -------------------------
# _theme_layer <herramienta> <dir-herramienta> <tpl-relativa-repo> <destino>
# Politicas:
#   - sin dir de la herramienta -> paso omitido (como alacritty);
#   - destino existe SIN header generado -> migracion unica: backup lateral
#     .bak-YYYYMMDD y escritura de la version gestionada (aprobado para
#     tmux/fastfetch/yazi/btop); de resto manda dotfiles_backup por corrida;
#   - registro en THEME_LAYER_<HERRAMIENTA> para el manifiesto theme.json.
_theme_layer() {
  local name="$1" dir="$2" tpl="$3" out="$4" tmp
  [ -d "$dir" ] || { printf '##log %s no detectado; paso omitido\n' "$name"; return 1; }
  if [ -f "$out" ] && ! grep -qF 'Generado por scripts/apply-theme' "$out" 2>/dev/null; then
    local bak="$out.bak-$(date +%Y%m%d)"
    [ -e "$bak" ] || cp -p "$out" "$bak" 2>/dev/null || true
    printf '##log %s no estaba gestionado; migracion unica (backup %s)\n' "$out" "$bak"
  fi
  tmp="$(mktemp)"
  theme_render_toml "$REPO_DIR/$tpl" "$tmp" || { rm -f "$tmp"; return 1; }
  if grep -q '{{' "$tmp"; then
    rm -f "$tmp"
    printf '##warn Plantilla %s con tokens sin resolver; no se escribio\n' "$tpl"
    return 1
  fi
  dotfiles_backup "$out" || { rm -f "$tmp"; return 1; }
  mkdir -p "$(dirname "$out")"
  dotfiles_atomic_write "$out" 644 < "$tmp"
  rm -f "$tmp"
  export "THEME_LAYER_${name^^}=$out"
  printf '##log %s aplicado (tema %s)\n' "$name" "$THEME_NAME"
  return 0
}

apply_fastfetch() {
  _theme_layer fastfetch "$HOME/.config/fastfetch" \
    config/fastfetch/config.jsonc.tpl "$HOME/.config/fastfetch/config.jsonc" || true
}

apply_yazi() {
  _theme_layer yazi "$HOME/.config/yazi" \
    config/yazi/theme.toml.tpl "$HOME/.config/yazi/theme.toml" || true
}

# --- tmux --------------------------------------------------------------------
# dotfiles-theme.conf es el archivo gestionado; ademas se agrega UNA linea
# source-file al final de ~/.config/tmux/tmux.conf (unica escritura fuera del
# archivo gestionado, aprobada): al ir al final pisa los estilos hardcodeados
# que el usuario tuviera. Los hex viejos quedan alli pero sin efecto;
# theme-doctor.sh lo trata como excepcion documentada.
apply_tmux() {
  local dir="$HOME/.config/tmux" out conf
  _theme_layer tmux "$dir" config/tmux/theme.conf.tpl "$dir/dotfiles-theme.conf" || return 0
  out="$dir/dotfiles-theme.conf"
  conf="$dir/tmux.conf"
  # shortcut: si no hay tmux.conf se crea solo con el source; si el usuario
  # usa ~/.tmux.conf, ampliar para sourcear desde ese archivo.
  [ -f "$conf" ] || : > "$conf"
  if ! grep -qF 'dotfiles-theme.conf' "$conf"; then
    dotfiles_backup "$conf" || return 0
    printf '\nsource-file "%s"\n' "$out" >> "$conf"
    printf '##log tmux.conf: anadido source-file de %s (respaldo en backups)\n' "$out"
  fi
}

# --- btop --------------------------------------------------------------------
# Theme propio por tema en themes/<THEME_NAME>.theme (se conservan los de otros
# temas) + color_theme en btop.conf (solo esa linea, el resto es de btop).
apply_btop() {
  local dir="$HOME/.config/btop" conf
  _theme_layer btop "$dir" config/btop/theme.tpl "$dir/themes/$THEME_NAME.theme" || return 0
  conf="$dir/btop.conf"
  [ -f "$conf" ] || return 0
  if grep -q '^color_theme' "$conf"; then
    grep -qF "color_theme = \"$THEME_NAME\"" "$conf" && return 0
    dotfiles_backup "$conf" || return 0
    sed -i "s/^color_theme[[:space:]]*=[[:space:]]*\"[^\"]*\"/color_theme = \"$THEME_NAME\"/" "$conf"
  else
    dotfiles_backup "$conf" || return 0
    printf 'color_theme = "%s"\n' "$THEME_NAME" >> "$conf"
  fi
  printf '##log btop color_theme -> %s\n' "$THEME_NAME"
}

apply_alacritty
if [ "$MODE" = "all" ]; then
  apply_shell
  apply_git
  apply_lazygit
  apply_herdr
  apply_nvim
  apply_tmux
  apply_fastfetch
  apply_yazi
  apply_btop
  check_opencode
  theme_write_manifest
  printf '##log Tema %s aplicado (fuente %s)\n' "$THEME_NAME" "$THEME_FONT_FAMILY"
fi
