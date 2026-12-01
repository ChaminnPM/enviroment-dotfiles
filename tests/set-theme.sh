#!/usr/bin/env bash
# tests/set-theme.sh - self-check bash puro (sin framework) del flujo
# set-theme -> apply-theme (capas lazygit/herdr/nvim, bashrc, manifiesto,
# cli.json, themes opencode con bg transparent y panel /quota temizado).
# Corre en un HOME sandbox con una COPIA del repo para no tocar la maquina
# real (cli.json del repo, /mnt/c). Ver plan quick-theme-switch §6.
set -uo pipefail

SRC_REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
REPO="$WORK/repo"
HOME_DIR="$WORK/home"
WIN_DIR="$WORK/win"

mkdir -p "$HOME_DIR" "$WIN_DIR" "$REPO"
cp -R "$SRC_REPO/scripts" "$SRC_REPO/config" "$REPO/" 2>/dev/null || {
  echo "FAIL: no se pudo copiar el repo al sandbox" >&2
  exit 1
}

export HOME="$HOME_DIR"
export REPO_DIR="$REPO"
export OPENCODE_DIR="$HOME_DIR/.config/opencode"
export DOTFILES_ENV=linux
# Aisla el interop: aunque la maquina tenga /mnt/c, el test escribe SOLO aqui.
export THEME_WINDOWS_USER_DIR="$WIN_DIR"
# Sin alacritty ni git-interpolables en el PATH de prueba.
export PATH="/usr/bin:/bin"
unset NO_COLOR 2>/dev/null || true

FAILED=0
pass() { printf 'ok   - %s\n' "$1"; }
fail() { printf 'FAIL - %s\n' "$1" >&2; FAILED=$((FAILED + 1)); }
check() { if eval "$2"; then pass "$1"; else fail "$1"; fi; }

# Scaffolding del sandbox: bashrc con la linea preexistente, dirs de capas y
# cli.json instalado.
printf '# bashrc de prueba\nexport THEME_ENV_FILE="$HOME/antes/dracula.env"\n' > "$HOME_DIR/.bashrc"
mkdir -p "$HOME_DIR/.config/lazygit" "$HOME_DIR/.config/nvim/lua/plugins"
mkdir -p "$HOME_DIR/.config/herdr" "$OPENCODE_DIR"
cat > "$HOME_DIR/.config/herdr/config.toml" <<'EOF'
onboarding = false

[theme]
name = "terminal"
auto_switch = false

# [theme.custom] suelto, sin marcadores (debe absorberse)
[theme.custom]
accent = "#000000"
green = "#000000"

[keys]
previous_agent = "prefix+ctrl+p"
EOF
printf '{"theme":{"name":"dracula","mode":"dark"}}\n' > "$OPENCODE_DIR/cli.json"
printf '{"theme":{"name":"dracula","mode":"dark"}}\n' > "$REPO/config/opencode/cli.json"
# "Copia Windows" simulada: la capa herdr/nvim debe escribir tambien aqui.
mkdir -p "$WIN_DIR/.config/herdr" "$WIN_DIR/.config/nvim/lua/plugins" "$WIN_DIR/.config/opencode"
printf '[theme]\nname = "terminal"\n\n[theme.custom]\naccent = "#000000"\n\n[keys]\nk = 1\n' \
  > "$WIN_DIR/.config/herdr/config.toml"
# Config Alacritty "ya gestionada": sin el binario (WSL real), apply-theme
# refresca la existente y asi se puede auditar el render del overlay.
mkdir -p "$HOME_DIR/.config/alacritty"
printf '# Generado por scripts/apply-theme.sh desde el tema activo (config/theme/*.env).\n' \
  > "$HOME_DIR/.config/alacritty/alacritty.toml"

ST="bash $REPO/scripts/set-theme.sh"

# Fakes de tmux/herdr para la recarga en vivo: registran sus args en
# reload.log y simulan "servidor corriendo" segun existan tmux.up/herdr.up.
# Siempre van primero en PATH: el tmux/herdr reales de la maquina nunca se
# invoca desde el sandbox.
FAKE="$WORK/bin"
mkdir -p "$FAKE"
cat > "$FAKE/tmux" <<EOF
#!/bin/sh
case "\$1" in
  ls) [ -f '$WORK/tmux.up' ] || exit 1; exit 0 ;;
  *) echo "tmux \$*" >> '$WORK/reload.log'; exit 0 ;;
esac
EOF
cat > "$FAKE/herdr" <<EOF
#!/bin/sh
case "\$1 \$2" in
  'status server') [ -f '$WORK/herdr.up' ] || exit 1; echo 'status: running'; exit 0 ;;
  *) echo "herdr \$*" >> '$WORK/reload.log'; exit 0 ;;
esac
EOF
chmod 755 "$FAKE/tmux" "$FAKE/herdr"
export PATH="$FAKE:$PATH"

# Cuatro capas viejas en jade SIN header generado (espejo de la maquina real):
# la primera corrida debe migrarlas (backup lateral .bak-YYYYMMDD) y gestionarlas.
mkdir -p "$HOME_DIR/.config/tmux" "$HOME_DIR/.config/fastfetch" \
         "$HOME_DIR/.config/yazi" "$HOME_DIR/.config/btop/themes"
cat > "$HOME_DIR/.config/tmux/tmux.conf" <<'EOF'
# Jade Crane Dark - tmux theme
set -g status-style "bg=#13291f,fg=#e4dcc4"
set -g prefix2 C-a
EOF
printf '{ "display": { "color": { "keys": "#5fb58a" } } }\n' > "$HOME_DIR/.config/fastfetch/config.jsonc"
printf '# Jade Crane Dark theme for yazi\n[mgr]\ncwd = { fg = "#5fc2b4" }\n' > "$HOME_DIR/.config/yazi/theme.toml"
printf 'color_theme = "jade-crane-dark"\n' > "$HOME_DIR/.config/btop/btop.conf"
printf 'theme[main_bg]="#0b1d17"\n' > "$HOME_DIR/.config/btop/themes/jade-crane-dark.theme"

# --- 1. tema inexistente: exit != 0 y nada escrito --------------------------
out="$($ST no-existe --no-windows 2>&1)"; rc=$?
check "tema inexistente sale con rc!=0" "[ $rc -ne 0 ]"
check "error lista los disponibles" "printf '%s' \"$out\" | grep -q 'Disponibles: dracula,jade-crane-dark,osaka-jade'"
check "nada escrito (bashrc intacto)" "! grep -q 'jade-crane-dark' '$HOME_DIR/.bashrc'"

# --- 2. --list con swatch ----------------------------------------------------
out="$($ST --list)"
check "--list muestra los 3 temas" "printf '%s' \"$out\" | grep -q dracula && printf '%s' \"$out\" | grep -q jade-crane-dark && printf '%s' \"$out\" | grep -q osaka-jade"
check "--list imprime codigos truecolor" "printf '%s' \"$out\" | grep -q '48;2;'"

# --- 3. dry-run no escribe ---------------------------------------------------
before="$(cat "$HOME_DIR/.bashrc")"
# cmp (no comparar strings via eval): el bashrc generado contiene sintaxis
# (<(...)) que romperia un check entrecomillado.
$ST jade-crane-dark --no-windows --dry-run >/dev/null 2>&1
cmp -s "$HOME_DIR/.bashrc" <(printf '%s\n' "$before"); rc=$?
check "dry-run deja ~/.bashrc intacto" "[ $rc -eq 0 ]"
check "dry-run no crea el manifiesto" "[ ! -f '$HOME_DIR/.config/enviroment-dotfiles/theme.json' ]"

# --- 4. aplicacion completa ---------------------------------------------------
$ST jade-crane-dark --no-windows >"$WORK/apply1.log" 2>&1
rc=$?
check "set-theme jade termina rc=0 (rc=$rc, ver $WORK/apply1.log)" "[ $rc -eq 0 ]"
check "bashrc: linea THEME_ENV_FILE reescrita con el tema" "grep -q '^export THEME_ENV_FILE=\"$REPO/config/theme/jade-crane-dark.env\"' '$HOME_DIR/.bashrc'"
check "bashrc: bloque con THEME_NAME de jade" "grep -q \"export THEME_NAME='jade-crane-dark'\" '$HOME_DIR/.bashrc'"
check "bashrc: bloque con THEME_ENV_FILE simple-quoted (linea gestionada)" "grep -qF \"export THEME_ENV_FILE='$REPO/config/theme/jade-crane-dark.env'\" '$HOME_DIR/.bashrc'"
check "manifiesto con env_file" "grep -q '\"env_file\"' '$HOME_DIR/.config/enviroment-dotfiles/theme.json'"
check "lazygit generado con header" "grep -qF 'Generado por scripts/apply-theme' '$HOME_DIR/.config/lazygit/config.yml'"
check "lazygit usa token de borde" "grep -qF '#2f4d3f' '$HOME_DIR/.config/lazygit/config.yml'"
check "herdr tiene marcadores del bloque" "grep -qF '>>> dotfiles-theme (herdr)' '$HOME_DIR/.config/herdr/config.toml'"
check "herdr absorbe el bloque suelto (un solo header [theme.custom])" "[ \$(grep -cE '^\[theme\.custom\][[:space:]]*$' '$HOME_DIR/.config/herdr/config.toml') -eq 1 ]"
check "herdr conserva [keys] del usuario" "grep -qF 'previous_agent' '$HOME_DIR/.config/herdr/config.toml'"
check "herdr con acento de jade" "grep -q 'accent = \"#5fb58a\"' '$HOME_DIR/.config/herdr/config.toml'"
check "nvim bamboo.lua generado con header" "grep -qF 'Generado por scripts/apply-theme' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
check "bamboo.lua sin {{ sin renderizar" "! grep -q '{{' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
check "bamboo.lua con bg0 del .env" "grep -qF '\"#0b1d17\"' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
check "bamboo.lua con THEME_NVIM_BG_D" "grep -qF '\"#07150f\"' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
check "cli.json instalado actualizado" "grep -q '\"name\": \"jade-crane-dark\"' '$OPENCODE_DIR/cli.json'"
check "cli.json del repo actualizado" "grep -q '\"name\": \"jade-crane-dark\"' '$REPO/config/opencode/cli.json'"
check "copia Windows herdr gestionada" "grep -qF '>>> dotfiles-theme (herdr)' '$WIN_DIR/.config/herdr/config.toml'"
check "copia Windows herdr conserva keys" "grep -qF 'k = 1' '$WIN_DIR/.config/herdr/config.toml'"
check "copia Windows bamboo.lua generada" "grep -qF 'Generado por scripts/apply-theme' '$WIN_DIR/.config/nvim/lua/plugins/bamboo.lua'"

# --- 4c. transparencia de terminales host (tokens + capas) -------------------
envs_have_transparency() {
  local n
  for n in dracula jade-crane-dark osaka-jade; do
    grep -qF "THEME_WT_ACRYLIC='true'" "$REPO/config/theme/$n.env" || return 1
    grep -qF "THEME_WT_OPACITY='70'" "$REPO/config/theme/$n.env" || return 1
    grep -qF "THEME_ALACRITTY_OPACITY='0.7'" "$REPO/config/theme/$n.env" || return 1
  done
}
check "los 3 .env declaran los tokens de transparencia (true/70/0.7)" "envs_have_transparency"
check "theme.sh: defaults con los 3 tokens de transparencia" \
  "grep -qF 'THEME_WT_ACRYLIC=true' '$REPO/scripts/lib/theme.sh' && grep -qF 'THEME_WT_OPACITY=70' '$REPO/scripts/lib/theme.sh' && grep -qF 'THEME_ALACRITTY_OPACITY=0.7' '$REPO/scripts/lib/theme.sh'"
check "theme.sh: export de los 3 tokens" \
  "grep -qF 'export THEME_WT_ACRYLIC THEME_WT_OPACITY THEME_ALACRITTY_OPACITY' '$REPO/scripts/lib/theme.sh'"
check "theme.psm1: defaults espejo de los 3 tokens" \
  "grep -qF \"THEME_WT_ACRYLIC     = 'true'\" '$REPO/scripts/lib/theme.psm1' && grep -qF \"THEME_WT_OPACITY     = '70'\" '$REPO/scripts/lib/theme.psm1' && grep -qF \"THEME_ALACRITTY_OPACITY = '0.7'\" '$REPO/scripts/lib/theme.psm1'"
check "theme.psm1: capa WT escribe useAcrylic + opacity en defaults" \
  "grep -qF \"defaults['useAcrylic']\" '$REPO/scripts/lib/theme.psm1' && grep -qF \"defaults['opacity']\" '$REPO/scripts/lib/theme.psm1'"
check "common.toml.tpl: seccion [window] con token de opacity" \
  "grep -qF '[window]' '$REPO/config/alacritty/common.toml.tpl' && grep -qF 'opacity = {{THEME_ALACRITTY_OPACITY}}' '$REPO/config/alacritty/common.toml.tpl'"
check "alacritty renderizado: window.opacity=0.7 desde el tema" \
  "grep -qF 'opacity = 0.7' '$HOME_DIR/.config/alacritty/alacritty.toml' && ! grep -q '{{' '$HOME_DIR/.config/alacritty/alacritty.toml'"
check "apply-theme.ps1: Alacritty Windows fuerza opacity 1.0 (sin blur, fondo solido del tema)" \
  "grep -qF \"values['THEME_ALACRITTY_OPACITY'] = '1.0'\" '$REPO/scripts/apply-theme.ps1'"

# --- 4d. capas Windows: el tema resuelto goberna TODAS las capas -------------
# Regresion 2026-11-30: alacritty.toml/perfiles de Windows quedaron en el tema
# viejo (registro User congelado) pese a set-theme con -ThemeEnvFile. Los greps
# exigen el patron actual: resolver UNA vez arriba y pasar -Theme a cada capa.
AT="$REPO/scripts/apply-theme.ps1"
# Lineas de codigo (sin comentarios) que vuelven a resolver el tema: debe ser
# exactamente el Read-DotfilesTheme inicial; Get-DotfilesThemeEnvFile/registro
# estan prohibidos dentro del script (solo theme.psm1 los conoce).
check "ps1: Read-DotfilesTheme se llama una sola vez" \
  "[ \$(grep -vE '^[[:space:]]*#' '$AT' | grep -c 'Read-DotfilesTheme') -eq 1 ]"
check "ps1: ninguna capa re-resuelve el tema (ni env ni registro)" \
  "! grep -vE '^[[:space:]]*#' '$AT' | grep -qE 'Get-DotfilesThemeEnvFile|GetEnvironmentVariable'"
# Cada llamada a una capa Invoke-*Theme (bloque de ejecucion) pasa -Theme $theme.
bad_theme_calls="$(grep -E '^[[:space:]]*(if [^{]*)?\{?[[:space:]]*Invoke-(Terminal|Alacritty|Profile|Prompt|Git|Lazygit|Herdr|Nvim)Theme' "$AT" | grep -v -- '-Theme $theme' || true)"
check "ps1: toda capa Invoke-*Theme recibe -Theme \$theme" "[ -z \"\$bad_theme_calls\" ]"

# Funcional con interop: un entorno con el TEMA CONGELADO en un .env viejo
# (jade) + -ThemeEnvFile dracula debe generar SIEMPRE dracula. Si alguien
# elimina el binding parameter->env del ps1, el entorno congelado gana y el
# header queda jade -> FAIL. PATH viene aislado arriba, asi que powershell.exe
# se busca por su ruta canonica de Windows; sin WSL el bloque se omite.
PSW="$(command -v powershell.exe 2>/dev/null || true)"
[ -z "$PSW" ] && [ -x /mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe ] && \
  PSW=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
if [ -n "$PSW" ] && command -v wslpath >/dev/null 2>&1; then
  WSB="$WORK/win-sb"; mkdir -p "$WSB/home/.config" "$WSB/appdata"
  cp "$REPO/config/theme/jade-crane-dark.env" "$WSB/old.env"
  cp "$REPO/config/theme/dracula.env" "$WSB/new.env"
  W_OLD="$(wslpath -w "$WSB/old.env")"; W_NEW="$(wslpath -w "$WSB/new.env")"
  W_HOME="$(wslpath -w "$WSB/home")"; W_APP="$(wslpath -w "$WSB/appdata")"
  W_PS1="$(wslpath -w "$REPO/scripts/apply-theme.ps1")"; W_REPO="$(wslpath -w "$REPO")"
  # OJO: WSL no re-exporta el entorno Linux al hijo interop (lo documenta el
  # propio apply-theme.ps1); las variables se fijan DENTRO del wrapper -Command,
  # igual que make la corrida real de set-theme.sh con -ThemeEnvFile.
  pout="$("$PSW" -NoProfile -ExecutionPolicy Bypass -Command \
    "\$env:DOTFILES_HOME='$W_HOME'; \$env:DOTFILES_APPDATA='$W_APP'; \$env:DOTFILES_LOCALAPPDATA='$W_HOME\AppData\Local'; \$env:THEME_ENV_FILE='$W_OLD'; & '$W_PS1' -RepoDir '$W_REPO' -ThemeEnvFile '$W_NEW' -Alacritty; exit \$LASTEXITCODE" 2>&1)"
  prc=$?
  check "ps1 interop: -ThemeEnvFile gana al THEME_ENV_FILE congelado (rc=$prc)" \
    "grep -qF '# Tema: dracula' '$WSB/appdata/alacritty/alacritty.toml' && ! grep -qF '#0b1d17' '$WSB/appdata/alacritty/alacritty.toml'"
fi

# --- 4a. /quota con tema activo + instalaciones nuevas sin sidebar rezagado --
QG="$REPO/config/opencode/plugins/google-quota/tui.tsx"
check "quota lee theme.current (claves planas de OpenCode 2.x: borde=accent del tema)" \
  "grep -qF 'raw?.current' '$QG' && grep -qE 'accent: *flat\.accent' '$QG'"
check "quota sin hex fijo como via principal (hex solo tras ??)" \
  "grep -qE 'fallback|ultimo recurso' '$QG' && ! grep -E 'borderColor=' '$QG' | grep -q '\"#bd93f9\"'"
check "opencode.jsonc del repo sin el plugin del sidebar rezagado" \
  "! grep -q '\"@arandevcode' '$REPO/config/opencode/opencode.jsonc'"
check "themes WSL sincronizados desde el repo (capa opencode)" \
  "[ -f '$OPENCODE_DIR/themes/jade-crane-dark.json' ] && [ -f '$OPENCODE_DIR/themes/dracula.json' ] && [ -f '$OPENCODE_DIR/themes/osaka-jade.json' ]"
check "jade sincronizado con background.base transparent" \
  "python3 -c \"import json,sys; sys.exit(0 if json.load(open('$OPENCODE_DIR/themes/jade-crane-dark.json'))['base']['background']['base']=='transparent' else 1)\""
check "copia Windows themes sincronizada (bg transparent)" \
  "python3 -c \"import json,sys; sys.exit(0 if json.load(open('$WIN_DIR/.config/opencode/themes/jade-crane-dark.json'))['base']['background']['base']=='transparent' else 1)\""
check "manifiesto registra la capa opencode" \
  "grep -q '\"opencode\"' '$HOME_DIR/.config/enviroment-dotfiles/theme.json'"

# --- 4b. tmux/fastfetch/yazi/btop: migracion unica + generacion (jade) -------
TODAY="$(date +%Y%m%d)"
check "tmux dotfiles-theme.conf generado con header" "grep -qF 'Generado por scripts/apply-theme' '$HOME_DIR/.config/tmux/dotfiles-theme.conf'"
check "tmux dotfiles-theme.conf con acento de jade" "grep -qF '#5fb58a' '$HOME_DIR/.config/tmux/dotfiles-theme.conf'"
check "tmux.conf obtiene source-file del theme" "grep -qF \"source-file \\\"$HOME_DIR/.config/tmux/dotfiles-theme.conf\\\"\" '$HOME_DIR/.config/tmux/tmux.conf'"
check "tmux.conf conserva config del usuario (prefix2)" "grep -qF 'prefix2' '$HOME_DIR/.config/tmux/tmux.conf'"
check "fastfetch migrado: backup lateral .bak-YYYYMMDD" "[ -f '$HOME_DIR/.config/fastfetch/config.jsonc.bak-$TODAY' ]"
check "fastfetch gestionado con header y acento jade" "grep -qF 'Generado por scripts/apply-theme' '$HOME_DIR/.config/fastfetch/config.jsonc' && grep -qF '#5fb58a' '$HOME_DIR/.config/fastfetch/config.jsonc'"
check "yazi migrado con backup lateral (contenido jade)" "[ -f '$HOME_DIR/.config/yazi/theme.toml.bak-$TODAY' ] && grep -qF '#5fc2b4' '$HOME_DIR/.config/yazi/theme.toml.bak-$TODAY'"
check "yazi gestionado con acento jade" "grep -qF '#5fb58a' '$HOME_DIR/.config/yazi/theme.toml'"
check "btop theme jade regenerado con header" "grep -qF 'Generado por scripts/apply-theme' '$HOME_DIR/.config/btop/themes/jade-crane-dark.theme'"
check "btop.conf color_theme jade (ya era, sin cambio)" "grep -qF 'color_theme = \"jade-crane-dark\"' '$HOME_DIR/.config/btop/btop.conf'"
check "manifiesto registra las capas nuevas" "grep -q '\"tmux\"' '$HOME_DIR/.config/enviroment-dotfiles/theme.json' && grep -q '\"btop\"' '$HOME_DIR/.config/enviroment-dotfiles/theme.json' && grep -q '\"fastfetch\"' '$HOME_DIR/.config/enviroment-dotfiles/theme.json' && grep -q '\"yazi\"' '$HOME_DIR/.config/enviroment-dotfiles/theme.json'"

# --- 5. ida/vuelta dracula -> jade -------------------------------------------
$ST dracula --no-windows >"$WORK/apply2.log" 2>&1
check "vuelta a dracula rc=0" "[ $? -eq 0 ]"
check "bashrc bloque THEME_NAME=dracula" "grep -q \"export THEME_NAME='dracula'\" '$HOME_DIR/.bashrc'"
check "herdr acento dracula" "grep -q 'accent = \"#bd93f9\"' '$HOME_DIR/.config/herdr/config.toml'"
check "bamboo.lua bg0 dracula" "grep -qF '\"#282a36\"' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
check "bamboo.lua sin {{ (dracula)" "! grep -q '{{' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
# Punto 3 en dracula: el override themes/dracula.json (fondo = terminal) pisa
# al built-in homonimo y debe llevar el acento oficial purple.
check "dracula.json instalado con background.base transparent" \
  "python3 -c \"import json,sys; sys.exit(0 if json.load(open('$OPENCODE_DIR/themes/dracula.json'))['base']['background']['base']=='transparent' else 1)\""
check "dracula.json con accent oficial #bd93f9 (hue.purple)" \
  "grep -qF '\"accent\": \"\$hue.purple\"' '$OPENCODE_DIR/themes/dracula.json' && grep -qF '\"300\": \"#bd93f9\"' '$OPENCODE_DIR/themes/dracula.json'"
check "dracula.json copiado a la config OpenCode de Windows" \
  "python3 -c \"import json,sys; sys.exit(0 if json.load(open('$WIN_DIR/.config/opencode/themes/dracula.json'))['base']['background']['base']=='transparent' else 1)\""

# Capas nuevas: en dracula no debe quedar NINGUN hex de jade
for f in tmux/dotfiles-theme.conf fastfetch/config.jsonc yazi/theme.toml btop/themes/dracula.theme; do
  check "$f en dracula (sin #5fb58a ni #0b1d17)" \
    "grep -qE '#282a36|#f8f8f2|#bd93f9|#8be9fd' '$HOME_DIR/.config/$f' && ! grep -qE '#5fb58a|#0b1d17|#e4dcc4' '$HOME_DIR/.config/$f'"
done
check "btop.conf color_theme -> dracula" "grep -qF 'color_theme = \"dracula\"' '$HOME_DIR/.config/btop/btop.conf'"
# Roles dracula oficial: acento = purple/pink; #50fa7b solo semantico
# (diff/agregado, exito git, medidores y rampas donde el dracula.theme de
# btop lo usa). Ver README, seccion de tokens.
check "lazygit activeBorderColor purple" "grep -A1 'activeBorderColor:' '$HOME_DIR/.config/lazygit/config.yml' | grep -q '#bd93f9'"
check "lazygit sin verde en slots de acento" "! grep -A1 'activeBorderColor:' '$HOME_DIR/.config/lazygit/config.yml' | grep -q '#50fa7b'"
check "tmux status-left bg purple" "grep 'status-left' '$HOME_DIR/.config/tmux/dotfiles-theme.conf' | grep -q '#bd93f9'"
check "tmux status/ventana activa sin verde" "! grep -E 'status-left|status-right|window-status-current|pane-active-border|mode-style|clock-mode' '$HOME_DIR/.config/tmux/dotfiles-theme.conf' | grep -q '#50fa7b'"
check "fastfetch keys purple" "grep '\"keys\"' '$HOME_DIR/.config/fastfetch/config.jsonc' | grep -q '#bd93f9'"
check "yazi marker purple" "grep 'marker_selected' '$HOME_DIR/.config/yazi/theme.toml' | grep -q '#bd93f9'"
check "yazi sin verde (green no es rol aqui)" "! grep -q '#50fa7b' '$HOME_DIR/.config/yazi/theme.toml'"
check "btop cpu_box purple (oficial)" "grep 'cpu_box' '$HOME_DIR/.config/btop/themes/dracula.theme' | grep -q '#bd93f9'"
check "btop hi_fg/cpu_start/temp_start/free_start/download_end sin verde" "! grep -E 'hi_fg|cpu_box|cpu_start|temp_start|free_start|download_end' '$HOME_DIR/.config/btop/themes/dracula.theme' | grep -q '#50fa7b'"
check "bashrc exporta THEME_DIRCOLORS_FILE (dracula.dircolors)" "grep -qF \"export THEME_DIRCOLORS_FILE='$REPO/config/theme/dracula.dircolors'\" '$HOME_DIR/.bashrc'"

$ST jade-crane-dark --no-windows >"$WORK/apply3.log" 2>&1
check "re-ida a jade rc=0" "[ $? -eq 0 ]"
check "bashrc vuelve a jade" "grep -q \"export THEME_NAME='jade-crane-dark'\" '$HOME_DIR/.bashrc'"
check "herdr vuelve a jade" "grep -q 'accent = \"#5fb58a\"' '$HOME_DIR/.config/herdr/config.toml'"
check "bamboo.lua vuelve a jade (bg0)" "grep -qF '\"#0b1d17\"' '$HOME_DIR/.config/nvim/lua/plugins/bamboo.lua'"
check "bloque de herdr no se duplica en la vuelta" "[ \$(grep -cF '>>> dotfiles-theme (herdr)' '$HOME_DIR/.config/herdr/config.toml') -eq 1 ]"

# --- 6. idempotencia del bashrc ---------------------------------------------
# La linea suelta del usuario y la del bloque gestionado coexisten (el bloque
# va despues y manda); ninguna debe duplicarse al ida/vuelta.
check "bashrc: dos lineas THEME_ENV_FILE (suelta + bloque), no mas" "[ \$(grep -c '^export THEME_ENV_FILE=' '$HOME_DIR/.bashrc') -eq 2 ]"
check "bashrc: un solo bloque de tema" "[ \$(grep -cF '>>> dotfiles-theme (apply-theme.sh)' '$HOME_DIR/.bashrc') -eq 1 ]"

# --- 7. idempotencia de las capas nuevas + temas ajenos preservados ----------
$ST dracula --no-windows >"$WORK/apply4.log" 2>&1
check "segunda ida a dracula rc=0" "[ $? -eq 0 ]"
check "tmux.conf: una sola linea source-file" "[ \$(grep -cF 'source-file' '$HOME_DIR/.config/tmux/tmux.conf') -eq 1 ]"
check "dotfiles-theme.conf: un solo header" "[ \$(grep -cF 'Generado por scripts/apply-theme' '$HOME_DIR/.config/tmux/dotfiles-theme.conf') -eq 1 ]"
check "fastfetch: un solo backup lateral" "[ \$(ls -1 '$HOME_DIR/.config/fastfetch' | grep -c 'config.jsonc.bak-') -eq 1 ]"
check "yazi: un solo backup lateral" "[ \$(ls -1 '$HOME_DIR/.config/yazi' | grep -c 'theme.toml.bak-') -eq 1 ]"
check "btop conserva el theme de jade (no se borra)" "[ -f '$HOME_DIR/.config/btop/themes/jade-crane-dark.theme' ]"
check "btop theme dracula sin tokens sin resolver" "! grep -q '{{' '$HOME_DIR/.config/btop/themes/dracula.theme'"
check "themes opencode idempotentes: identicos al repo tras la segunda ida" \
  "(for f in '$REPO'/config/opencode/themes/*.json; do cmp -s \"\$f\" \"$OPENCODE_DIR/themes/\$(basename \"\$f\")\" || exit 1; done)"

# --- 8. recarga en vivo (fakes tmux/herdr) + funcion set-theme del bloque ----
check "sin servidor: tabla dice nada que recargar (apply1)" \
  "grep -q 'sin servidor tmux' '$WORK/apply1.log' && grep -q 'sin servidor herdr' '$WORK/apply1.log'"
check "sin servidor: reload.log no se escribe" "[ ! -f '$WORK/reload.log' ]"

touch "$WORK/tmux.up" "$WORK/herdr.up"
out="$($ST osaka-jade --no-windows 2>&1)"; rc=$?
check "apply con servidores vivos rc=0 (rc=$rc)" "[ $rc -eq 0 ]"
check "tmux invocado con source-file del conf gestionado" \
  "grep -qxF \"tmux source-file $HOME_DIR/.config/tmux/dotfiles-theme.conf\" '$WORK/reload.log'"
check "tmux refresh-client -S tras el source-file" "grep -qxF 'tmux refresh-client -S' '$WORK/reload.log'"
check "herdr invocado con server reload-config" "grep -qxF 'herdr server reload-config' '$WORK/reload.log'"
check "tabla marca tmux recargado" "printf '%s' \"$out\" | grep -q 'tmux.*✔ recargado'"
check "tabla marca herdr recargado" "printf '%s' \"$out\" | grep -q 'herdr.*✔ recargado'"

rm -f "$WORK/reload.log"
out="$($ST dracula --no-windows --no-reload 2>&1)"
check "--no-reload no invoca tmux/herdr" "[ ! -f '$WORK/reload.log' ]"
check "--no-reload queda dicho en la tabla" "printf '%s' \"$out\" | grep -qF 'omitida (--no-reload)'"

rm -f "$WORK/reload.log"
before="$(cat "$HOME_DIR/.bashrc")"
$ST --list >/dev/null 2>&1
$ST jade-crane-dark --no-windows --dry-run >/dev/null 2>&1
check "--list y --dry-run no recargan" "[ ! -f '$WORK/reload.log' ]"
cmp -s "$HOME_DIR/.bashrc" <(printf '%s\n' "$before"); rc=$?
check "--dry-run sigue sin escribir bashrc" "[ $rc -eq 0 ]"

check "bashrc: el bloque define la funcion set-theme" "grep -qF 'set-theme() {' '$HOME_DIR/.bashrc'"
check "bashrc: la funcion delega al script del repo" "grep -qF \"$REPO/scripts/set-theme.sh\" '$HOME_DIR/.bashrc'"
check "bashrc: la funcion se anuncia al script" "grep -qF 'DOTFILES_SET_THEME_VIA_FUNCTION=1' '$HOME_DIR/.bashrc'"
check "bashrc: la funcion no se duplica entre corridas" \
  "[ \$(grep -cF 'set-theme() {' '$HOME_DIR/.bashrc') -eq 1 ]"
fout="$(bash -c 'source <(sed -n "/^# >>> dotfiles-theme/,/^# <<</p" "$HOME/.bashrc"); type -t set-theme; set-theme --list' 2>&1)"
check "al fuentear SOLO el bloque, set-theme es funcion" "printf '%s\n' \"$fout\" | head -n1 | grep -qx function"
check "la funcion delega de verdad (--list con swatch)" "printf '%s' \"$fout\" | grep -q '48;2;'"
out="$(DOTFILES_SET_THEME_VIA_FUNCTION=1 $ST osaka-jade --no-windows --no-reload 2>&1)"
check "via funcion: la tabla marca bashrc recargado" "printf '%s' \"$out\" | grep -qE 'bashrc.*✔ recargado'"
out="$($ST dracula --no-windows --no-reload 2>&1)"
check "script a secas: la tabla pide source ~/.bashrc" "printf '%s' \"$out\" | grep -qE 'bashrc.*source ~/.bashrc'"

if [ "$FAILED" -gt 0 ]; then
  echo
  echo "$FAILED checks fallaron" >&2
  exit 1
fi
echo
echo 'set-theme.sh: todos los checks pasaron'
