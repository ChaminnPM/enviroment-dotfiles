# Windows nativo

Lanzador `install.py` -> `plan.json` (18 pasos). Sin WSL
y sin Git Bash: el motor es Python y `nui` ejecuta los pasos. El contrato esta en
[`STEPS.md`](STEPS.md). La instalacion y los modificadores comunes estan en el
[`README`](../README.md); aqui solo lo especifico de Windows.

## Requisitos

| Cosa | Minimo | Nota |
|---|---|---|
| SO | Windows 10 22H2 x64 | Windows 11 recomendado. ARM64 best-effort. |
| Python | 3.9 | `winget install --id Python.Python.3.13 --exact --scope user`; abre una terminal nueva después. |
| PowerShell | 5.1 | Se instala 7.x; el perfil generado necesita poder ejecutarse. |
| Terminal | Windows Terminal | Es el terminal objetivo; sustituye a Alacritty. |
| Utilidades | `curl.exe`, `tar.exe`, `icacls.exe` | Vienen con Windows 10 1803+. |
| OpenSSH Client | caracteristica del SO | `ssh`, `ssh-keygen`, `ssh-add`. |
| Administrador | **no** | Todo se instala por usuario. |

## Instalacion

```powershell
irm https://raw.githubusercontent.com/ChaminnPM/enviroment-dotfiles/main/install.py | py -3 -
```

`py -3` es el launcher oficial (`py.exe`); si usas `python -` verifica que no
sea el alias de la Microsoft Store (`python --version` debe responder una
versión). Sin Python no hay one-liner: instálalo primero con el comando de la
tabla de requisitos, abre una terminal nueva y repite la línea. `install.py` clona el
repo en `~/.config/enviroment-dotfiles/src` (o usa `--repo-dir <ruta>`),
verifica `bin/SHA256SUMS`, extrae `nui.exe` y lanza el plan. Modificadores:
`--dry-run`, `--only "Tema"`, `--plain`, `--non-interactive`, `--ref <rama|tag>`
y `--repo-dir <ruta>`. Variables equivalentes: `THEME`, `NUI_ONLY`,
`NUI_DRY_RUN`, `NUI_PLAIN`.

## Que instala

| Paso | Que hace |
|---|---|
| `Credenciales sudo` | Solo POSIX; en Windows registra que no aplica y continua. |
| `Dependencias base` | git, python + shim `python3`, OpenSSH, PowerShell 7, node, opencode y oh-my-posh (`config/windows/packages.json`); herdr tiene su paso. |
| `Tema` | Select del tema. Fija `THEME_ENV_FILE` (env + registro User) y aplica las capas desde Python: perfil de PowerShell (`Set-Theme` incluida), `theme.gitconfig`, lazygit (`%AppData%\lazygit\config.yml`, con migracion unica + backup), herdr/nvim si existen, manifiesto (`layers`), OpenCode `cli.json` + espejo `themes/*.json`, Windows Terminal (esquema, fuente Nerd y `useAcrylic`/`opacity` de `defaults`) y registro de fuentes. Las capas tmux/fastfetch/yazi/btop no existen en Windows nativo. Se puede fijar con `THEME=<nombre>`; default: tema activo, si no dracula. |
| `Fuente (JetBrains Mono Nerd)` | ZIP v3.4.0 a `%LOCALAPPDATA%\Microsoft\Windows\Fonts` + registro HKCU. |
| `Identidad Git (SSH)` | Claves ed25519, ACLs, perfiles por cuenta y manifiesto JSON. |
| `Registrar y probar llaves SSH` | Portapapeles, navegador y `ssh -T` con host keys pinnadas. |
| `Paquetes custom` | fzf, ripgrep, bat, eza, zoxide, fd, lazygit, Neovim y LazyVim (winget + ZIP de respaldo). |
| `Node + nvm` | Node LTS (winget ya lo deja en `Dependencias base`; el paso comprueba y persiste el PATH). |
| `Actualizar nvm (opcional)` | Solo si `~/.nvm` existe; en Windows normal no aplica. |
| `OpenCode` | `npm install -g @opencode/cli` (sin ZIP: así `opencode update --method npm` funciona). |
| `Restaurar configuracion` | Assets publicos a `~/.config/opencode` + `npm install`. |
| `graphify` | Copia la skill a `~/.config/opencode/skills`. |
| `oh-my-bash` | En Windows no aplica (el prompt es oh-my-posh, ya instalado). |
| `herdr` | Release oficial (`herdr.dev/latest.json` + SHA-256). |
| `Wrappers` | En Windows no aplica: `Set-Theme` queda en el perfil y `nui` da `sync`. |
| `Persistencia de entorno` | `env.ps1`, PATH de usuario (registro HKCU) y politica de ejecucion (`RemoteSigned` en `CurrentUser` si estaba en `Restricted`). |
| `Verificacion final` | Binarios, versiones, bloques de perfil, PATH y doctor. |

## Rutas

Todo lo gestionado vive en `~/.config/enviroment-dotfiles`:

```
~/.config/enviroment-dotfiles/
├── bin/            nui.exe, herdr.exe, python3.cmd
├── env.ps1         PATH idempotente (lo carga $PROFILE)
├── theme/          copia de config/theme/*.env (la del tema elegido)
├── themes/oh-my-posh/<THEME_OMP_THEME>.omp.json
├── windows-terminal/<tema>.json (fragmento de esquema)
├── logs/           un archivo por paso y por ejecucion
├── state/          resultados de formulario y confirmaciones
├── backups/        un respaldo por archivo y ejecucion
├── git-accounts.json
└── theme.json
```

Fuera de ese arbol solo escribe donde lo impone el sistema:

| Dato | Ruta |
|---|---|
| Config de OpenCode | `~/.config/opencode` |
| Claves y `known_hosts` | `~/.ssh` |
| Config global de git | `~/.gitconfig` (bloque gestionado) |
| Perfil de PowerShell | `Documents\PowerShell\profile.ps1` y `Documents\WindowsPowerShell\profile.ps1` |
| Fuente Nerd | `%LOCALAPPDATA%\Microsoft\Windows\Fonts` + HKCU |
| Windows Terminal | `%LOCALAPPDATA%\Packages\Microsoft.WindowsTerminal_*\LocalState\settings.json` |

## Paquetes

El mapeo esta en `config/windows/packages.json`: ID de winget, alcance y ZIP de
respaldo pinnado. Sin admin se usa `winget --scope user`; si winget no esta o el
ID no resuelve, se usa el ZIP. Si tampoco hay red, el paso degrada a **aviso** y
la instalacion continua. Para traer winget donde no existe, actualiza "App
Installer" desde la Microsoft Store o `https://aka.ms/getwinget`.

Cada URL de respaldo se puede sobrescribir por variable de entorno (por ejemplo
`FZF_FALLBACK_URL`) sin editar el repo. `-MachineScope` eleva en bloque (una
sola UAC) en lugar de instalar por usuario.

## Problemas tipicos

**"No se puede ejecutar la politica de ejecucion".** El instalador no ejecuta
scripts de PowerShell; solo escribe el perfil generado. Si aparece al abrir la
terminal, ejecuta `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

**`git` falla con `bad config line 3 in ~/.gitconfig`.** Version antigua del
bloque gestionado: escribia rutas `C:\...` y git trata `\` como escape, asi que
rompia todos los comandos de git. Borra el bloque `# >>> dotfiles-gitconfig`
(o el archivo entero si solo contiene ese bloque), actualiza con el one-liner y
relanza `--only "Identidad Git (SSH)"`; el bloque se regenera con `/`.

**"No se puede cargar el archivo ...\profile.ps1 porque la ejecucion de scripts
esta deshabilitada".** El paso `Persistencia de entorno` escribe el perfil y
deja `RemoteSigned` en `CurrentUser` (registro, sin admin) si estaba en
`Restricted`; si una GPO lo impide, ejecuta a mano:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

La politica se lee al arrancar cada shell, asi que aplica tambien a las terminales
que abre herdr: hay que abrir una pestana nueva (las abiertas conservan el shell
donde fallo el perfil). Si `Get-ExecutionPolicy -List` muestra `MachinePolicy` o
`UserPolicy`, la fija una GPO y `CurrentUser` no manda.

**SmartScreen avisa de `nui.exe`.** El binario no esta firmado.
`Unblock-File "$HOME\.config\enviroment-dotfiles\bin\nui.exe"`. El checksum esta
en `bin/SHA256SUMS` y el instalador lo verifica antes de ejecutarlo.

## Prompt

El prompt es el puerto de `vscode`, el tema que usa oh-my-bash en Linux/WSL:
`usuario ➜ ruta (rama) $`, con los colores por slot ANSI (`0;32`, `1;34`,
`0;36`, `1;31`, `1;33`) que salen del `.env` elegido en `config/theme/*.env`.
Se elige con `THEME_OMP_THEME` en ese mismo archivo:

| Valor | Aspecto |
|---|---|
| `vscode` (default de dracula.env) | identico al de oh-my-bash, sin powerline |
| `dracula` | powerline Dracula con hora/rama/node |
| `jade-crane-dark` | powerline con la paleta Jade Crane Dark |
| `osaka-jade` | powerline con la paleta Osaka Jade |

Tras cambiarlo (o cambiar de tema con `set-theme`), relanza
`python install.py --only "Tema"` (el fichero se copia a
`~/.config/enviroment-dotfiles/themes/oh-my-posh/<tema>.omp.json` y el bloque del
perfil se reescribe solo). Desde una consola PowerShell ya abierta,
`Set-Theme <tema>` (la funcion que el propio bloque del perfil define) aplica y
refresca `$env:THEME_*` en esa misma consola; sin la funcion todavia, ventana
nueva.

**El panel se ve como texto plano.** Consola legacy sin VT o terminal menor de
64x14. Usa Windows Terminal o fuerza el modo texto con `--plain`.

**El instalador termina sin mostrar el panel ni los pasos.** La TUI necesita una
consola real; en consolas embebidas (por ejemplo el terminal de un IDE) puede
arrancar sin ella. Relanza con `--plain` (o `NUI_PLAIN=1`) para ver el runner de
texto completo; si el panel falla, el instalador ya cae solo a texto.

**Decenas de lineas de `icacls ... No se efectuo ninguna asignacion`.** Version
antigua del instalador que concedia permisos por nombre de cuenta. Actualiza el
repo y relanza: las ACL se aplican por SID (no dependen del idioma ni del nombre
del equipo) y, si fallan, se avisa una sola vez.

**Dice `winget: NO disponible` aunque `winget --version` funciona.** Version
antigua del instalador: solo aceptaba versiones sin prefijo y las actuales
imprimen `v1.29.x`. Actualiza el repo y relanza; `sync-dotfiles doctor` muestra
la version detectada.

**El paso `Restaurar configuracion` avisa `npm error ENOENT ... package.json`.** Version
antigua: `npm install --prefix` sigue leyendo el `package.json` del directorio
actual, asi que falla si lanzas el instalador desde `C:\Users\<tu>` (npm 10.x).
Actualiza el repo: npm se ejecuta ahora con su directorio de trabajo en
`~/.config/opencode`.

**Instale algo con winget y no aparece hasta abrir otra terminal.** Es el PATH:
winget lo escribe en el registro y los procesos ya abiertos no lo ven. El
instalador refresca la sesion tras instalar, y ademas localiza los paquetes
portables que winget deja en `%LOCALAPPDATA%\Microsoft\WinGet\Packages` sin
crear shim en `WinGet\Links` (los anade al PATH de usuario). Si aun asi falta,
abre una terminal nueva.

**`Set-PSReadLineOption: 'Prompt' is not a valid color property` al abrir PowerShell.**
Version antigua del bloque de tema: `Prompt` no es una propiedad de color de
PSReadLine. Actualiza el repo y relanza el paso del tema.

**Windows Terminal avisa "Se encontraron errores al cargar la configuracion de
usuario" y habla de un `colorScheme` no valido.** Version antigua del esquema
Dracula: le faltaba el color ANSI `blue` y Windows Terminal invalida el esquema
entero. Actualiza el repo y relanza `--only "Tema"` (hace respaldo de
`settings.json` antes de tocarlo).

**`ssh -T git@github.com` dice "Host key verification failed".** Falta el
`known_hosts` pinnado: relanza el paso `Identidad Git (SSH)`. Nunca se usa
`ssh-keyscan`.

**OpenSSH rechaza la clave ("UNPROTECTED PRIVATE KEY FILE").** La ACL esta
abierta; `doctor` lo detecta y relanzar el paso de identidad la corrige con
`icacls`.

**La fuente no aparece en Windows Terminal.** Las ventanas abiertas no
reescanean fuentes: relanza `--only "Fuente"` y abre una ventana nueva.

**El instalador se corto a mitad.** Relanzalo: los pasos son idempotentes y cada
archivo tocado tiene respaldo en `backups/`.

## Transparencia del terminal (WT vs Alacritty)

- **Windows Terminal es el host recomendado** en Windows nativo: `useAcrylic` +
  `opacity` del tema dan el fondo translucido CON desenfoque (acrylic propio de
  Windows).
- **Alacritty en Windows NO puede igualarlo**: `window.blur` esta documentado
  (man alacritty 0.17.0) solo para macOS/KDE-Wayland; no hay blur en Windows y
  no hay hack soportado. Lo maximo alcanzable es semitransparencia SIN blur.
- Medido el 2026-12-01 en el host (Intel UHD Graphics, Alacritty 0.17.0,
  `alacritty -vv` + captura de pixeles con ventana de prueba de fondo
  `#ff0000`): el log muestra `supports_transparency: Some(false)`
  (`buffer_type: Rgb`, WGL) pero el compositor de Windows SI aplica el alpha:
  maximizado y windowed dan overlay semitransparente real (pixel medido
  consistente con `0.7*fondo + 0.3*detrás`). `debug.prefer_egl=true` no cambia
  el contexto elegido (mismo `Picked GL Config`), asi que no se agrega token
  para ello.
- Ojo con la illusion de "opacidad nula": si el wallpaper es de la paleta del
  tema (p. ej. jade sobre `#0b1d17`), la semitransparencia se ve identica al
  escritorio. Prueba diagnostica: cambiar el fondo a un color contrastante y
  mirar si tiñe.
- **Alacritty en Windows usa el fondo SOLIDO del tema**: la capa ps1 fuerza
  `window.opacity = 1.0` (sin blur la semitransparencia solo muestra el
  wallpaper crudo). `THEME_ALACRITTY_OPACITY` del `.env` aplica solo a
  Linux/WSL; para translucidez con desenfoque en Windows, el host es WT con
  acrylic. En maquinas donde el overlay no se pinta (GPU AMD, issues upstream
  #8978/#7283) esto ya esta cubierto por defecto.

## Desinstalar

No hay desinstalador automatico. Para revertir:

1. Quita los bloques `# >>> dotfiles-...` de `$PROFILE`, el bloque
   `# >>> dotfiles-gitconfig` de `~/.gitconfig` y el `# >>> dotfiles-managed` de
   `~/.ssh/config`.
2. Borra `~/.config/enviroment-dotfiles` y, si no la usas para nada mas,
   `~/.config/opencode`.
3. Desinstala las herramientas con winget (`winget uninstall Neovim.Neovim`, ...).

## Atribuciones

- `dracula.omp.json` (y los puertos `jade-crane-dark`/`osaka-jade`):
  oh-my-posh (MIT). Los colores salen del `.env` activo en `config/theme/*.env`.
- JetBrainsMono Nerd Font v3.4.0: `ryanoasis/nerd-fonts` (MIT).
- Esquemas de Windows Terminal: generados desde la misma paleta
  (`config/windows-terminal/<tema>.json`).
