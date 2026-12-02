# enviroment-dotfiles

Entorno portable de desarrollo: OpenCode, Neovim/LazyVim, herramientas CLI y un
tema para todas las herramientas (dracula, jade-crane-dark u osaka-jade; el
activo se elige en el instalador o con `set-theme`), instalado con un comando en
Linux, WSL y Windows nativo. macOS no esta soportado.

## Prerequisitos

| Plataforma | Necesario | Comando |
|---|---|---|
| Linux / WSL | Python 3.9+, git, curl | `sudo apt install python3 git curl` (Debian/Ubuntu) · `sudo dnf install python3 git curl` (Fedora/RHEL) · `sudo pacman -S python git curl` (Arch) |
| Windows | Python 3.9+ | `winget install --id Python.Python.3.13 --exact --scope user` |
| macOS | — | No soportado |

`git` es opcional: el instalador clona si existe y si no descarga el tarball;
el resto de dependencias las resuelve el propio plan con el gestor nativo. Tras
instalar Python abre una terminal nueva (o usa `py -3`). No hay launchers
`.cmd`/`.sh`/`.ps1`: `install.py` es la única entrada en todos los sistemas.

## Instalacion

**Linux / WSL** (Debian/Ubuntu, Fedora/RHEL, Arch, openSUSE, Alpine):

```bash
curl -fsSL https://raw.githubusercontent.com/ChaminnPM/enviroment-dotfiles/main/install.py | python3 -
```

Requiere `curl` y Python 3.9+ (con `git` clona; sin `git` descarga el tarball
del repo). Si ya tienes el checkout, `python3 install.py` hace lo mismo. Las
banderas van despues del `-`:
`curl -fsSL .../install.py | python3 - --dry-run`.

**Windows nativo** (10 22H2+ / 11, x64; sin WSL y sin Git Bash), con Python
3.9+ instalado:

```powershell
irm https://raw.githubusercontent.com/ChaminnPM/enviroment-dotfiles/main/install.py | py -3 -
```

`py` (el launcher de Python) viene con el instalador oficial; si prefieres
`python -`, comprueba que no sea el alias de la Microsoft Store. Sin Python no
hay one-liner: instálalo primero (comando en [Prerequisitos](#prerequisitos)),
abre una terminal nueva y ejecuta la misma línea. En Linux/WSL se asume curl y
Python 3.9+ (sin `curl | bash` y sin PowerShell).

El launcher verifica `bin/SHA256SUMS`, extrae `nui` y ejecuta `plan.json`. El
checkout queda en `~/.config/enviroment-dotfiles/src` y se reutiliza en la
siguiente corrida (usa `--repo-dir <ruta>` para forzar otro). Todos los pasos
son Python: el unico codigo de shell que queda en el repo es la configuracion
generada para el usuario (`~/.bashrc`, perfil de PowerShell).

| | Linux / WSL | Windows nativo |
|---|---|---|
| Paquetes | `apt-get` / `dnf` / `pacman` / `zypper` / `apk` | winget (`--scope user`) + ZIPs pinnados |
| Administrador | `sudo` solo para paquetes del sistema | **no** por defecto |
| Shell y prompt | bash + oh-my-bash | PowerShell + oh-my-posh |
| Terminal | Alacritty (si ya esta instalado) | Windows Terminal |

## Que instala

- **Dependencias base**: git, curl, tar, openssh-client y compilador C en
  Linux/WSL; git, Python, OpenSSH, PowerShell 7 y oh-my-posh en Windows.
- **CLI**: fzf, ripgrep, bat, eza, zoxide, fd y lazygit.
- **Neovim** (> 0.11.2) con LazyVim.
- **Node LTS** (descarga oficial de nodejs.org) y **OpenCode**
  (`@opencode/cli` en Windows; binario oficial en Linux/WSL). El paso
  `Actualizar nvm (opcional)` solo actua si `~/.nvm` ya es un clon git.
- **Prompt**: oh-my-bash (Linux/WSL) u oh-my-posh (Windows) con el **mismo
  tema `vscode` en las dos capas** (`usuario -> ruta (rama) $`).
- **Un solo tema** en Alacritty, Windows Terminal, prompt, bat, eza, fzf,
  git, lazygit, herdr, nvim, tmux, fastfetch, yazi, btop y OpenCode, con la
  fuente JetBrainsMono Nerd Font
  v3.4.0 instalada. El tema se elige en el paso **`Tema`** del instalador
  (select con los temas de `config/theme/*.env`), o sin panel con las variables
  `THEME` / `THEME_ENV_FILE`. Default: el tema ya activo
  (env/registro/manifiesto); si no hay ninguno, dracula.
- **Configuracion publica** en `~/.config/opencode`: agentes, skills (incluidas
  las externas `graphify` y `security-audit`), plugins y `AGENTS.md`.
- **Identidad Git/SSH**: una cuenta personal obligatoria y hasta 3 espacios con
  clave y `includeIf` propios (paso opcional).
- **herdr** y el wrapper `sync-dotfiles`.

Todo lo que gestiona el instalador queda en `~/.config/enviroment-dotfiles`
(bin, env, logs y tema aplicado). Fuera de ahi solo escribe donde lo obligan las
herramientas: `~/.config/opencode`, `~/.ssh`, `~/.gitconfig`, `~/.bashrc` /
`~/.profile` / `~/.bash_profile` y, en Windows, el perfil de PowerShell, el
registro de fuentes y `settings.json` de Windows Terminal.

## Modificadores

Los mismos en Linux/WSL y Windows: `install.py` y `nui` comparten banderas. Las
variables `NUI_PLAIN`, `NUI_DRY_RUN`, `NUI_NONINTERACTIVE`, `NUI_NO_COLOR`,
`NUI_ONLY`, `REPO_REF` y `THEME` hacen lo mismo sin pasar banderas.

| Que hace | Bandera |
|---|---|
| Muestra toda la salida (sin panel) | `--plain` (o `--verbose`) |
| Imprime el plan de pasos y no ejecuta | `--dry-run` |
| Sin preguntas: defaults y modo texto | `--non-interactive` |
| Desactiva el color | `--no-color` |
| Solo los pasos cuyo titulo coincida | `--only "<texto>"` |
| Rama o tag del repo a clonar | `--ref <ref>` |
| Checkout ya clonado | `--repo-dir <ruta>` |

Ejemplos:

```bash
python3 install.py --dry-run
python3 install.py --only "OpenCode"
```

`--only` filtra **solo por titulo** y no resuelve dependencias: si relanzas un
paso suelto, asume que los anteriores ya se ejecutaron.

Pasos (titulos para `--only`): `Credenciales sudo`, `Dependencias base`,
`Tema`, `Fuente (JetBrains Mono Nerd)`, `Identidad Git (SSH)`, `Registrar y probar
llaves SSH`, `Paquetes custom`, `Node + nvm`, `Actualizar nvm (opcional)`,
`OpenCode`, `Restaurar configuracion`, `Alacritty (opcional)`,
`graphify`, `oh-my-bash`, `herdr`, `Wrappers`, `Persistencia de entorno`,
`Verificacion final`.

> **Aviso:** el paso se renombro de `Tema (Dracula)` a `Tema` y se movio al
> inicio del panel (tras `Dependencias base`) para que la eleccion alcance a
> Fuente/Alacritty/WT/oh-my-*. Rutinas que usaban `--only "Tema (Dracula)"`
> dejan de matchear: usan `--only "Tema"`.

## Cambiar de tema: `set-theme`

Una vez instalado, `set-theme` (wrapper en `~/.local/bin`, lo instala el paso
`Wrappers`) reaplica el entorno completo en un comando:

```bash
set-theme --list                # temas con swatch truecolor (marca el activo)
set-theme osaka-jade            # aplica: bashrc, alacritty, git, lazygit,
                                # herdr, nvim (bamboo.lua), tmux, fastfetch,
                                # yazi, btop, cli.json x3, themes opencode
                                # (bg transparent) y, desde WSL,
                                # tambien la cuenta Windows (/mnt/c)
set-theme dracula --no-windows  # sin tocar /mnt/c
set-theme osaka-jade --no-reload # sin recarga en vivo de tmux/herdr
set-theme jade-crane-dark --dry-run
```

Al terminar, `set-theme` recarga en vivo lo mecanicamente posible: `tmux
source-file` sobre el servidor activo, `herdr server reload-config` si el
server corre, y `~/.bashrc` via la funcion `set-theme` que el propio bloque
gestionado define (en bash pisa al wrapper de PATH y re-fuentea solo el
bloque al terminar; desde zsh o el wrapper directo queda `source ~/.bashrc`).
En Windows el perfil de PowerShell define `Set-Theme <tema>`, espejo de esa
funcion. Lo no automatizable (Alacritty, nvim, lazygit, btop, yazi, opencode:
no se matan procesos del usuario) queda marcado en la tabla final como
"ventana/app nueva".

Capas gestionadas por `scripts/dotfiles_lib/theme.py` (manifiesto con sus
rutas en `~/.config/enviroment-dotfiles/theme.json`, campo `layers`):

| Capa | Archivo gestionado | Notas |
|---|---|---|
| bashrc (bat/eza/fzf/ls) | bloque de `~/.bashrc` | `dircolors` via `config/theme/<tema>.dircolors` |
| git (delta/diff) | `~/.config/git/theme.gitconfig` | |
| lazygit | WSL `~/.config/lazygit/config.yml`; Win `%AppData%\lazygit\config.yml` | en Windows migrar la config vieja con backup `.bak-YYYYMMDD` |
| herdr | bloque `[theme.custom]` de `config.toml` | resto del archivo es del usuario |
| nvim | `lua/plugins/bamboo.lua` | copia WSL + Windows |
| tmux | `~/.config/tmux/dotfiles-theme.conf` | la capa anade ademas una linea `source-file` al final de `tmux.conf` (backup previo); los hex viejos del usuario quedan pero sin efecto |
| fastfetch | `~/.config/fastfetch/config.jsonc` | migracion unica con backup lateral |
| yazi | `~/.config/yazi/theme.toml` | migracion unica con backup lateral |
| btop | `~/.config/btop/themes/<tema>.theme` + linea `color_theme` de `btop.conf` | se conservan los themes de otros temas |
| Alacritty / WT / OpenCode | `alacritty.toml`, esquema WT, `cli.json` x3 + espejo de `config/opencode/themes/*.json` a `~/.config/opencode/themes` (WSL y copia Windows) | los themes fijan `background.base: "transparent"`: OpenCode usa el fondo real de la terminal (WT/Alacritty), como el theme `terminal` de herdr; `themes/dracula.json` existe SOLO para eso (el built-in no admite fondo transparente) y pisa al built-in homonimo porque los archivos de `themes/` tienen prioridad sobre los embebidos. La transparencia del terminal host tambien es del tema: WT gestiona `useAcrylic`/`opacity` en `defaults` (`THEME_WT_ACRYLIC`/`THEME_WT_OPACITY`) y Alacritty `window.opacity` (`THEME_ALACRITTY_OPACITY`, solo Linux/WSL: en Windows no hay blur — `window.blur` solo macOS/KDE-Wayland — y la capa de Windows fuerza fondo solido 1.0; el host con desenfoque es WT+acrylic, mediciones y fallbacks en [`docs/WINDOWS.md`](docs/WINDOWS.md)) |

En OpenCode, el panel `/quota` (`plugins/google-quota`) lee los colores del
tema activo via la API del TUI (`theme.current`: `accent`, `textMuted`,
`backgroundPanel`, `success/warning/error`; los hex del archivo son ultimo
recurso), asi que sus bordes siguen a `set-theme` sin capa extra. El plugin
`@arandevcode/opencode-quota-extended` —el sidebar derecho de tarjetas de
cota, que ademas genera el snapshot que lee `/quota`— NO va en el repo base:
en Windows mostraba tarjetas rezagadas ("00") sin logins. Es opcional por
maquina: quien lo quiera, que lo agregue a su `~/.config/opencode/opencode.jsonc`
(en WSL esta puesto, con comentario en el archivo; ojo, `sync-dotfiles push` sube
esa copia tal cual — revisar el diff antes de pushear).

Tokens de rol (ademas de la paleta base en `config/theme/*.env`):

| Token | Rol | dracula | jade-crane-dark | osaka-jade |
|---|---|---|---|---|
| `THEME_ACCENT` | acento/UI: bordes activos, item actual, marcadores, keys fastfetch, herdr `accent` | `#bd93f9` purple | `#5fb58a` verde jade (su cursor historico, look sin cambio) | `#2DD5B7` teal |
| `THEME_ACCENT_2` | enfasis secundario (modo select de yazi, etc.) | `#ff79c6` pink | `#c792b8` magenta | `#D2689C` pink |
| `THEME_GREEN` | SOLO semantico: diff agregado, rama/exito git, ejecutables, rampas de btop donde el `dracula.theme` oficial lo usa | `#50fa7b` | `#86c27a` | `#549e6a` |

OpenCode: `dracula` y `osaka-jade` son temas BUILT-IN del binario (paleta
oficial correcta); NO llevan JSON custom en `themes/` porque los archivos de
`~/.config/opencode/themes/*.json` pisan al built-in homonimo. Solo
`jade-crane-dark` tiene custom (no existe built-in). `cli.json` apunta por
nombre (`"theme": {"name": "dracula"}`).

Si una config destino existe SIN header generado, tmux/fastfetch/yazi/btop se
migran una vez (backup `.bak-YYYYMMDD` + version gestionada, politica aprobada);
las demas capas nunca pisan archivos no gestionados. `sync-dotfiles doctor`
audita la maquina contra deriva de hex de otros temas u huerfanos.

Pendiente a proposito: `osaka-jade` no tiene `.dircolors` (su `ls` cae a los
defaults de `dircolors -b` hasta que se cree `config/theme/osaka-jade.dircolors`).

La fuente de verdad sigue siendo `config/theme/<tema>.env`: `set-theme`
reescribe la linea `export THEME_ENV_FILE=` de `~/.bashrc`, reaplica todas las
capas desde Python y —si hay `/mnt/c`— copia el `.env` y el manifiesto a la
cuenta Windows (las capas de Windows se escriben como datos, sin PowerShell).
Termina con la tabla de recargas: lo que se aplico en vivo (tmux, herdr) y
"ventana/app nueva" para lo no automatizable (terminal nueva, reiniciar
lazygit/nvim/opencode/btop/yazi…). `--list` y `--dry-run` no escriben nada.

Nota: `~/.bashrc` puede tener una linea `THEME_ENV_FILE` antigua fuera del
bloque gestionado; el bloque (que va despues) manda y `set-theme` reescribe
ambas a la misma ruta, asi que puede borrarse la suelta sin riesgo.

## Despues de instalar

- Abre una terminal nueva: el entorno se carga solo (`env.sh` / `env.ps1`).
  No uses `exec $SHELL`.
- `sync-dotfiles doctor` comprueba versiones, permisos, bloques y tema;
  `sync-dotfiles pull` / `push` sincroniza la configuracion con el repo.
- Los logs y los respaldos de cada archivo tocado estan en
  `~/.config/enviroment-dotfiles/logs` y `.../backups`.
- Cada paso es idempotente: si algo falla, relanzalo con `--only`.

## Documentacion

- [`docs/WINDOWS.md`](docs/WINDOWS.md): requisitos, rutas, paquetes y problemas
  tipicos de Windows nativo.
- [`docs/PLATFORMS.md`](docs/PLATFORMS.md): soporte y verificacion por
  plataforma.
- [`docs/STEPS.md`](docs/STEPS.md): contrato interno entre `nui` y los pasos
  Python (mantenimiento del repo).
