# Contrato de pasos (nui <-> Python)

Documento interno de mantenimiento. Para instalar el entorno, ver el
[`README`](../README.md).

`nui install` ejecuta `plan.json` (schema 2) y cada paso es un `kind` implementado
en Go; en este repo todos los pasos usan `kind: "run"` y delegan en
`scripts/dotfiles.py` (Python). No hay `bash -c` ni `pwsh -Command`: `nui` no
interpreta cadenas, solo argv.

## 1. Plan de pasos (JSON)

```json
{
  "title": "AGENTS ENVIRONMENT",
  "schema": 2,
  "notes": ["Comandos: sync-dotfiles pull/push"],
  "steps": [
    {
      "title": "Dependencias base",
      "kind": "run",
      "argv": ["$DOTFILES_PY", "scripts/dotfiles.py", "deps"],
      "cwd": "$REPO_DIR",
      "timeoutSec": 1800,
      "optional": false,
      "estimate": 45,
      "inputs": []
    }
  ]
}
```

| Campo | Que hace |
|---|---|
| `schema` | Debe ser `2`. Schema 1 (con `cmd`/`shell`) se rechaza. |
| `kind` | `run`, `require-cmd`, `copy`, `download`, `extract-gz`, `mkdir`, `managed-block`, `path-add`, `git-clone`. |
| `argv` | argv literal; `nui` expande variables de entorno en cada elemento. |
| `cwd` | Directorio de trabajo (admite `$REPO_DIR`). |
| `optional` | Si falla, se registra como aviso y la instalacion continua. |
| `estimate` | Segundos estimados, solo para el progreso visual. |
| `inputs` | Formulario que el panel resuelve **antes** de ejecutar el paso. |

Validacion: `loadPlan` rechaza kinds desconocidos, `argv` vacio, `timeoutSec`
negativo, `inputs` sin nombre, `select` sin opciones y `show_if` que referencia un
campo no previo. `options_from` solo se admite en `select` sin opciones estaticas.

## 2. Directivas por stdout

Un paso habla con el panel escribiendo lineas en stdout:

| Directiva | Efecto |
|---|---|
| `##progress 45` | Porcentaje del paso en curso. |
| `##log texto` | Linea limpia en el panel (no se guarda como error). |
| `##title texto` | Renombra el paso en vivo. |
| `##warn texto` | Marca el paso como aviso y continua. |
| `##confirm <id> <pregunta>` | Pregunta en el panel; bloquea hasta la respuesta. |

`scripts/dotfiles_lib/common.py` expone `log()`, `warn()`, `progress()`,
`title()` y `confirm()`, que emitidas asi cuando corren dentro del panel
(`NUI_STATE_DIR`/`NUI_STEP_RESULT` presentes).

## 3. Variables de entorno del runner

| Variable | La pone | La lee |
|---|---|---|
| `NUI_STATE_DIR` | runner | pasos (estado, `sudo-pass`, confirmaciones) |
| `NUI_STEP_RESULT` | runner | paso (ruta del archivo de resultados) |
| `confirm-<id>.env` | `nui` al responder | `common.confirm()` |
| `NUI_ENV_FILE` | launcher/runner | persistencia de PATH |
| `DOTFILES_PY` | `install.py` | `plan.json` (argv) |
| `REPO_DIR`, `DOTFILES_HOME` | launcher | motor Python |
| `NUI_PLAIN`, `NUI_NONINTERACTIVE`, `NUI_DRY_RUN`, `NUI_NO_COLOR`, `NUI_ONLY` | usuario | runner |

Sin `DOTFILES_PY` los pasos no arrancan: `nui install` se invoca siempre desde
`install.py`.

## 4. Formato de resultados de formulario

`NUI_STEP_RESULT` es un archivo con pares `clave='valor'` (quoting POSIX):

```bash
p_name='Chaminn'
extras='bat
eza'
```

`common.read_results()` lo parsea sin evaluar codigo. Los valores multilinea
(`select ... many`) llegan separados por `\n`; los campos ocultos por `show_if`
llegan vacios.

## 5. Confirmaciones dentro de un paso

`##confirm <id> <pregunta>` hace que el panel escriba la respuesta en
`$NUI_STATE_DIR/confirm-<id>.env`. `common.confirm()` espera el archivo (max 5
min). En modo texto pregunta por consola. Esto evita lanzar una segunda TUI de
bubbletea sobre la misma terminal.

## 6. Titulos de paso

Los titulos son identificadores de cara al usuario: `--only <texto>` filtra por
ellos y la documentacion los cita. Cualquier cambio exige actualizar `plan.json`,
`README.md` y `docs/`.

`plan.json` es el unico origen de la lista: `Credenciales sudo`,
`Dependencias base`, `Tema`, `Fuente (JetBrains Mono Nerd)`, `Identidad Git
(SSH)`, `Registrar y probar llaves SSH`, `Paquetes custom`, `Node + nvm`,
`Actualizar nvm (opcional)`, `OpenCode`, `Restaurar configuracion`,
`Alacritty (opcional)`, `graphify`, `oh-my-bash`, `herdr`, `Wrappers`,
`Persistencia de entorno`, `Verificacion final`.

El paso `Tema` es pre-requisito del resto de capas de color: lleva
`inputs: [select tema]` y persiste `THEME_ENV_FILE` (registro User en Windows,
`env.sh` en POSIX). `scripts/dotfiles_lib/theme.py` aplica las capas: alacritty,
bashrc (bat/eza/fzf/ls), git, lazygit, herdr, nvim, tmux, fastfetch, yazi, btop,
OpenCode (`cli.json` + espejo `themes/*.json`) y, en Windows, perfil de
PowerShell, esquema/fuente de Windows Terminal, fuentes y registro. En WSL
tambien copia las capas de datos a la cuenta Windows. La primera corrida migra
configs viejas sin header con backup lateral `.bak-YYYYMMDD`. Falta dircolors de
osaka-jade a proposito.

## 7. Reglas de seguridad del runner

- Ningun dato del usuario se interpola en una cadena de shell: argv literal.
- `eval` / `Invoke-Expression` no se usan sobre entrada externa.
- Logs y resultados se crean `0600` dentro de directorios `0700`
  (en Windows: ACL restringida al usuario).
- `nui` se verifica con `bin/SHA256SUMS` antes de ejecutarse.
- La contrasena de sudo solo vive en `$NUI_STATE_DIR/sudo-pass` (0600) durante la
  instalacion y se borra en el ultimo paso.
- La cancelacion mata el arbol de procesos del paso (grupos POSIX / Job Object +
  `taskkill /T`).
