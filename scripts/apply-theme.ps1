#!/usr/bin/env pwsh
# apply-theme.ps1 - aplica el tema canonico (config/theme/*.env) a
# las herramientas de Windows nativo.
#
# Uso:
#   pwsh -File scripts/apply-theme.ps1              # todo
#   pwsh -File scripts/apply-theme.ps1 -Terminal    # solo Windows Terminal
#   pwsh -File scripts/apply-theme.ps1 -ProfileOnly # solo el perfil de PS
#   pwsh -File scripts/apply-theme.ps1 -Alacritty   # solo Alacritty
#
# Equivalente de scripts/apply-theme.sh. NUNCA sobrescribe configuracion de
# usuario que no este dentro de un bloque gestionado; en Windows Terminal se
# respeta la regla adicional de no tocar un settings.json que no se pueda
# analizar.
#
# Alacritty corre en Windows (el que lanza WSL): su config vive en %APPDATA%
# y usa las mismas plantillas que el bash, mas el overlay windows-wsl.

[CmdletBinding()]
param(
    [switch]$Terminal,
    [switch]$ProfileOnly,
    [switch]$GitOnly,
    [switch]$Alacritty,
    [string]$RepoDir,
    # Ruta del .env a aplicar. Imprescindible lanzado desde WSL (interop): el
    # proceso hijo no hereda el env de la sesion WSL y veria el
    # THEME_ENV_FILE congelado de la instancia (o del registro de otra corrida).
    [string]$ThemeEnvFile
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

if (-not $RepoDir) { $RepoDir = Split-Path -Parent $PSScriptRoot }
$env:REPO_DIR = $RepoDir
$LibDir = [IO.Path]::Combine($RepoDir, 'scripts', 'lib')
Import-Module (Join-Path $LibDir 'dotfiles.psm1') -Force
Import-Module (Join-Path $LibDir 'theme.psm1') -Force
Import-Module (Join-Path $LibDir 'ui.psm1') -Force

# Validar DESPUES de importar ui.psm1: Write-UiError todavia no existia antes
# del Import-Module y el fallo de un -ThemeEnvFile inexistivo moria con un
# CommandNotFound en vez del mensaje y rc=1 esperados.
if ($ThemeEnvFile) {
    if (Test-Path -LiteralPath $ThemeEnvFile -PathType Leaf) {
        $env:THEME_ENV_FILE = $ThemeEnvFile
    } else {
        Write-UiError "ThemeEnvFile no existe: $ThemeEnvFile"
        exit 1
    }
}

# Invariantes anti-deriva (incidente 2026-11-30: el registro User congelaba un
# tema viejo y las capas Windows divergian del -ThemeEnvFile pedido):
#   1. el tema se resuelve UNA sola vez aqui (Read-DotfilesTheme, que pone
#      $env:THEME_ENV_FILE -la opcion del parameter- por encima del registro y
#      del manifiesto);
#   2. abajo NINGUN Invoke-*Theme vuelve a resolver: todos reciben -Theme y
#      renderizan desde esa tabla. tests/set-theme.sh y Theme.Tests.ps1 lo
#      exigen estructuralmente.
$Paths = Get-DotfilesPaths
$env:NUI_ENV_FILE = if ($env:NUI_ENV_FILE) { $env:NUI_ENV_FILE } else { $Paths.EnvFile }
$theme = Read-DotfilesTheme
if (-not $theme['__file']) {
    Write-UiError 'No se encontro config/theme/*.env'
    exit 1
}
Set-DotfilesThemeEnv -Theme $theme

# Persistencia de la eleccion: Get-DotfilesThemeEnvFile lee el registro User en
# procesos sin perfil (interop desde WSL). Con DOTFILES_HOME de pruebas se omite
# para no tocar el registro real de la cuenta.
if ((Test-DotfilesWindows) -and -not $env:DOTFILES_HOME) {
    try {
        [Environment]::SetEnvironmentVariable('THEME_ENV_FILE', [string]$theme['__file'], 'User')
        Write-UiStepLog 'Registro User: THEME_ENV_FILE actualizado'
    } catch {
        Write-UiWarn "no se pudo escribir el registro User THEME_ENV_FILE: $($_.Exception.Message)"
    }
}

$onlyOne = $Terminal -or $ProfileOnly -or $GitOnly -or $Alacritty

# --- Alacritty (Windows) ---------------------------------------------------

function Invoke-AlacrittyTheme {
    param([hashtable]$Theme, [hashtable]$Paths)

    $out = Join-DotfilesPath -Base $Paths.AppData -Child 'alacritty/alacritty.toml'
    if ((Test-Path -LiteralPath $out -PathType Leaf) -and
        -not (Select-String -LiteralPath $out -SimpleMatch 'Generado por scripts/apply-theme' -Quiet)) {
        # Nunca pisar una config propia del usuario que no este gestionada.
        Write-UiDim "Alacritty: $out no esta gestionado; no se sobrescribe"
        return
    }

    # Tokens del overlay WSL (el bash los exporta al entorno).
    $values = $Theme.Clone()
    $values['THEME_WSL_WORKDIR'] = if ($env:THEME_WSL_WORKDIR) { $env:THEME_WSL_WORKDIR } else { $Paths.Home }
    $values['THEME_WSL_DISTRO'] = if ($env:THEME_WSL_DISTRO) { $env:THEME_WSL_DISTRO } else { 'Debian' }
    # wsl.exe expande ~ al home del usuario Linux (--cd '~').
    $values['THEME_WSL_HOME'] = if ($env:THEME_WSL_HOME) { $env:THEME_WSL_HOME } else { '~' }
    # Alacritty en Windows no tiene blur (window.blur solo macOS/KDE-Wayland):
    # la semitransparencia deja ver el wallpaper crudo y no aporta nada. Aqui
    # el fondo del tema va solido; para translucidez con desenfoque el host es
    # Windows Terminal (useAcrylic/opacity). THEME_ALACRITTY_OPACITY aplica
    # solo a Linux/WSL.
    $values['THEME_ALACRITTY_OPACITY'] = '1.0'

    $common = Join-DotfilesPath -Base $RepoDir -Child 'config/alacritty/common.toml.tpl'
    $overlay = Join-DotfilesPath -Base $RepoDir -Child 'config/alacritty/windows-wsl.toml.tpl'
    $content = (Get-DotfilesRenderedTemplate -TemplatePath $common -Values $values) + "`n" +
               (Get-DotfilesRenderedTemplate -TemplatePath $overlay -Values $values)

    Backup-DotfilesFile -Path $out | Out-Null
    Write-DotfilesFile -Path $out -Content $content -Encoding 'utf8' | Out-Null
    $env:THEME_LAYER_ALACRITTY = $out
    Write-UiStepLog "Alacritty aplicado en $out"
}

# --- Windows Terminal ------------------------------------------------------

function Invoke-TerminalTheme {
    param([hashtable]$Theme)
    $r = Set-DotfilesWindowsTerminalTheme -Theme $Theme
    if (Test-DotfilesResultSkipped -Result $r) {
        Write-UiDim "Windows Terminal: $($r.detail)"
        return
    }
    if ($r.ok) { Write-UiOk $r.detail } else { Write-UiWarn $r.detail }
}

# --- perfil de PowerShell ---------------------------------------------------

$script:SetThemeFnTemplate = @'
# Set-Theme: aplica un tema (config\theme\<nombre>.env) y refresca el bloque
# dotfiles-theme del perfil EN ESTA consola. Equivalente de la funcion
# set-theme del bloque de ~/.bashrc.
function Set-Theme {
    param([Parameter(Mandatory = $true, Position = 0)][string]$Name)
    $repo = '@@REPO@@'
    $envFile = Join-Path $repo ('config\theme\' + $Name + '.env')
    if (-not (Test-Path -LiteralPath $envFile)) { Write-Error ("tema no existe: " + $Name); return }
    $ps = if (Get-Command pwsh -ErrorAction SilentlyContinue) { 'pwsh' } else { 'powershell' }
    & $ps -NoProfile -ExecutionPolicy Bypass -File (Join-Path $repo 'scripts\apply-theme.ps1') -RepoDir $repo -ThemeEnvFile $envFile
    if ($LASTEXITCODE -ne 0) { Write-Error 'apply-theme.ps1 no confirmo exito; el perfil no se refresco'; return }
    # Re-ejecuta solo el bloque gestionado del perfil (no todo el perfil) para
    # que $env:THEME_* queden frescos en esta consola. El repo gestiona
    # profile.ps1 (CurrentUserAllHosts), que no es el destino default de
    # $PROFILE: se prueban los dos paths y se toma el que tenga el bloque. Las
    # lineas del propio bloque empiezan con espacios, asi que los StartsWith
    # anclados no se detectan a si mismos.
    $pf = @($PROFILE.CurrentUserAllHosts, $PROFILE) |
        Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } |
        Where-Object { @(Get-Content -LiteralPath $_ | Where-Object { $_.StartsWith('# >>> dotfiles-theme') }).Count -gt 0 } |
        Select-Object -First 1
    if (-not $pf) { Write-Warning 'no hay bloque dotfiles-theme en el perfil; abre una consola nueva'; return }
    $in = $false; $block = @()
    foreach ($l in @(Get-Content -LiteralPath $pf)) {
        if ($l.StartsWith('# >>> dotfiles-theme')) { $in = $true; continue }
        if ($in -and $l.StartsWith('# <<< dotfiles-theme')) { break }
        if ($in) { $block += $l }
    }
    if ($block.Count) { . ([scriptblock]::Create(($block -join [Environment]::NewLine))) }
}
'@

function Invoke-ProfileTheme {
    param([hashtable]$Theme)

    # El cuerpo va dentro del bloque gestionado: lo de fuera del usuario se
    # conserva intacto.
    $body = @(
        "# Paleta y utilidades del tema $($Theme.THEME_NAME)",
        "`$env:THEME_NAME = '$($Theme.THEME_NAME.Replace("'", "''"))'",
        # Persistencia para shells lanzados desde WSL/remote (interop) donde el
        # registro de usuario no viaja: el perfil fija la fuente del tema.
        "`$env:THEME_ENV_FILE = '$([string]$Theme['__file'].Replace("'", "''"))'",
        "`$env:THEME_BG = '$($Theme.THEME_BG)'",
        "`$env:THEME_FG = '$($Theme.THEME_FG)'",
        "`$env:THEME_GREEN = '$($Theme.THEME_GREEN)'",
        "`$env:THEME_ORANGE = '$($Theme.THEME_ORANGE)'",
        "`$env:THEME_YELLOW = '$($Theme.THEME_YELLOW)'",
        "`$env:THEME_PURPLE = '$($Theme.THEME_PURPLE)'",
        "`$env:THEME_COMMENT = '$($Theme.THEME_COMMENT)'",
        "`$env:BAT_THEME = '$($Theme.THEME_BAT_THEME)'",
        "`$env:EZA_COLORS = '$($Theme.THEME_EZA_COLORS.Replace("'", "''"))'",
        "`$env:EXA_COLORS = '$($Theme.THEME_EZA_COLORS.Replace("'", "''"))'",
        "`$env:FZF_DEFAULT_OPTS = '$($Theme.THEME_FZF_OPTS.Replace("'", "''"))'",
        'if (Get-Module -ListAvailable PSReadLine) {',
        '    # Sin "Prompt": no es una propiedad de color de PSReadLine y rompia',
        '    # el perfil al arrancar. try/catch por si otra version no soporta',
        '    # alguna clave.',
        '    try {',
        '        Set-PSReadLineOption -Colors @{',
        "            Command   = '$($Theme.THEME_GREEN)'",
        "            Parameter = '$($Theme.THEME_ORANGE)'",
        "            String    = '$($Theme.THEME_YELLOW)'",
        "            Comment   = '$($Theme.THEME_COMMENT)'",
        '        }',
        '    } catch { }',
        '}',
        '# El perfil legacy de PowerShell 5.1 no carga modulos de PS7: se',
        '# protege con try para no romper la shell.',
        'try { if (Get-Module -ListAvailable Terminal-Icons) { Import-Module Terminal-Icons -ErrorAction Stop } } catch { }',
        # Set-Theme: espejo de la funcion set-theme del bloque de ~/.bashrc.
        # Aplica el tema y re-ejecuta solo el bloque gestionado del perfil,
        # todo en la consola actual. Va con here-string y .Replace (ordinal,
        # sin regex) porque el cuerpo es literal menos la ruta del repo.
        ( ($script:SetThemeFnTemplate).Replace('@@REPO@@', $RepoDir.Replace("'", "''")) )
    ) -join "`n"

    $r = Set-DotfilesProfileBlock -Kind 'theme' -Body $body
    if ($r.done.Count -gt 0) {
        Write-UiStepLog "Paleta aplicada al perfil de PowerShell ($($r.done.Count) archivo(s))"
    }
    if ($r.failed.Count -gt 0) {
        Write-UiWarn ("perfiles sin bloque de tema (o bloque incompleto): " + ($r.failed -join ', '))
        return $false
    }
    return $true
}

# --- git --------------------------------------------------------------------

function Invoke-GitTheme {
    param([hashtable]$Theme, [hashtable]$Paths)
    $dir = Join-Path $Paths.ConfigRoot 'git'
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $out = Join-Path $dir 'theme.gitconfig'
    # No hay plantilla: el gitconfig de colores se genera desde el .env activo,
    # igual que hace apply-theme.sh (unica fuente de verdad).
    $body = @"
# Generado por scripts/apply-theme.ps1 - tema $($Theme.THEME_NAME). No editar a mano.
# Espejo de apply-theme.sh: mismas claves y paleta desde el mismo .env.
[color]
    ui = auto
[color "branch"]
    current = "$($Theme.THEME_GREEN) bold"
    local = "$($Theme.THEME_PURPLE)"
    remote = "$($Theme.THEME_PINK)"
    upstream = "$($Theme.THEME_CYAN)"
    plain = "$($Theme.THEME_FG)"
[color "diff"]
    meta = "$($Theme.THEME_PURPLE) bold"
    frag = "$($Theme.THEME_CYAN)"
    func = "$($Theme.THEME_YELLOW)"
    old = "$($Theme.THEME_RED)"
    new = "$($Theme.THEME_GREEN)"
    commit = "$($Theme.THEME_YELLOW)"
    whitespace = "$($Theme.THEME_RED) reverse"
[color "status"]
    added = "$($Theme.THEME_GREEN)"
    changed = "$($Theme.THEME_YELLOW)"
    untracked = "$($Theme.THEME_PINK)"
    branch = "$($Theme.THEME_GREEN) bold"
    nobranch = "$($Theme.THEME_RED) bold"
    localBranch = "$($Theme.THEME_GREEN)"
    remoteBranch = "$($Theme.THEME_CYAN)"
[color "decorate"]
    HEAD = "$($Theme.THEME_CYAN) bold"
    branch = "$($Theme.THEME_GREEN) bold"
    remoteBranch = "$($Theme.THEME_PURPLE)"
    tag = "$($Theme.THEME_YELLOW) bold"
    stash = "$($Theme.THEME_PINK)"
    grafted = "$($Theme.THEME_RED) bold"
[color "interactive"]
    prompt = "$($Theme.THEME_CYAN) bold"
    header = "$($Theme.THEME_FG) bold"
    help = "$($Theme.THEME_COMMENT)"
    error = "$($Theme.THEME_RED) bold"
[color "grep"]
    context = "$($Theme.THEME_FG)"
    filename = "$($Theme.THEME_PURPLE)"
    function = "$($Theme.THEME_YELLOW)"
    linenumber = "$($Theme.THEME_COMMENT)"
    match = "$($Theme.THEME_GREEN) bold"
    selected = "$($Theme.THEME_FG)"
    separator = "$($Theme.THEME_COMMENT)"
[diff]
    colorMoved = zebra
[delta]
    navigate = true
    dark = true
    syntax-theme = ansi
    line-numbers = true
    minus-style = "syntax $($Theme.THEME_BG)"
    minus-emph-style = "syntax $($Theme.THEME_DIFF_DELETE_BG)"
    plus-style = "syntax $($Theme.THEME_BG)"
    plus-emph-style = "syntax $($Theme.THEME_DIFF_ADD_BG)"
    line-numbers-minus-style = "$($Theme.THEME_RED)"
    line-numbers-plus-style = "$($Theme.THEME_GREEN)"
    line-numbers-zero-style = "$($Theme.THEME_COMMENT)"
    file-style = "$($Theme.THEME_YELLOW) bold"
    file-decoration-style = "$($Theme.THEME_COMMENT) ul"
    hunk-header-style = "file line-number syntax"
    hunk-header-decoration-style = "$($Theme.THEME_COMMENT) box"
"@
    Backup-DotfilesFile -Path $out | Out-Null
    Write-DotfilesFile -Path $out -Content ($body + "`n") -Encoding 'utf8' | Out-Null
    $env:THEME_LAYER_GIT = $out
    Write-UiStepLog "Colores de git en $out"
    # El include del tema lo escribe setup-git-identity.ps1 dentro de su propio
    # bloque gestionado de ~/.gitconfig ([include] path = ...theme.gitconfig):
    # apply-theme no toca nunca ~/.gitconfig para no pelearse con ese script.
    return $true
}

# --- lazygit / herdr / nvim (capas generadas, espejo de apply-theme.sh) -----

# Mismos marcadores que apply-theme.sh: las dos capas escriben los mismos
# archivos (la copia Windows desde WSL y la nativa) y no deben duplicar bloques.
$script:HerdrHeader = '# >>> dotfiles-theme (herdr) - no editar'
$script:HerdrFooter = '# <<< dotfiles-theme'

function Invoke-LazygitTheme {
    param([hashtable]$Theme, [hashtable]$Paths, [string]$RepoDir)
    # lazygit en Windows lee %AppData%\lazygit\config.yml; $Paths.ConfigRoot
    # (.config) era una ruta muerta y el paso se omitia siempre. Se buscan las
    # dos y, si no existe ninguna config, se crea en %AppData% solo cuando el
    # binario lazygit esta en PATH.
    $candidates = @(
        (Join-Path $Paths.AppData 'lazygit'),
        (Join-Path $Paths.ConfigRoot 'lazygit')
    )
    $dir = $null
    foreach ($c in $candidates) {
        if (Test-Path -LiteralPath $c) { $dir = $c; break }
    }
    if (-not $dir) {
        if (-not (Get-Command lazygit -ErrorAction SilentlyContinue)) {
            Write-UiStepLog 'lazygit no detectado; paso omitido'
            return
        }
        $dir = $candidates[0]
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }
    $out = Join-Path $dir 'config.yml'
    if ((Test-Path -LiteralPath $out -PathType Leaf) -and
        -not (Select-String -LiteralPath $out -SimpleMatch 'Generado por scripts/apply-theme' -Quiet)) {
        # Migracion unica (aprobada para esta capa): la config huérfana de jade
        # se respalda como .bak-YYYYMMDD lateral y se reemplaza por la gestionada.
        $bak = "$out.bak-$(Get-Date -Format 'yyyyMMdd')"
        if (-not (Test-Path -LiteralPath $bak)) { Copy-Item -LiteralPath $out -Destination $bak }
        Write-UiStepLog "$out no estaba gestionado; migracion unica (backup $bak)"
    }
    $tpl = Join-DotfilesPath -Base $RepoDir -Child 'config/lazygit/config.yml.tpl'
    $content = Get-DotfilesRenderedTemplate -TemplatePath $tpl -Values $Theme
    if ($content -match '\{\{') {
        Write-UiWarn 'Plantilla lazygit con tokens sin resolver; no se escribio'
        return
    }
    Backup-DotfilesFile -Path $out | Out-Null
    Write-DotfilesFile -Path $out -Content ($content + "`n") -Encoding 'utf8' | Out-Null
    $env:THEME_LAYER_LAZYGIT = $out
    Write-UiStepLog "lazygit aplicado (tema $($Theme.THEME_NAME)) en $out"
}

function Set-HerdrCustomBlock {
    param([hashtable]$Theme, [string]$Cfg)
    # Primera corrida: absorbe un [theme.custom] suelto preexistente (sin
    # marcadores) para no dejarlo duplicado bajo el bloque gestionado.
    if (-not ((Get-DotfilesFileText -Path $Cfg) -match [regex]::Escape($script:HerdrHeader))) {
        $lines = @([IO.File]::ReadAllLines($Cfg, [System.Text.UTF8Encoding]::new($false)))
        $found = -1
        for ($i = 0; $i -lt $lines.Count; $i++) {
            if ($lines[$i] -match '^\[theme\.custom\]\s*$') { $found = $i; break }
        }
        if ($found -ge 0) {
            Backup-DotfilesFile -Path $Cfg | Out-Null
            $end = $lines.Count
            for ($j = $found + 1; $j -lt $lines.Count; $j++) {
                if ($lines[$j] -match '^\[') { $end = $j; break }
            }
            $kept = @()
            if ($found -gt 0) { $kept += $lines[0..($found - 1)] }
            if ($end -lt $lines.Count) { $kept += $lines[$end..($lines.Count - 1)] }
            [System.IO.File]::WriteAllLines($Cfg, $kept, (New-Object System.Text.UTF8Encoding($false)))
        }
    }
    $body = @(
        ('# Bloque gestionado por apply-theme (tema {0}): el resto del archivo' -f $Theme.THEME_NAME),
        '# (keys, ui, sound) es tuyo.',
        '[theme.custom]',
        ('accent = "{0}"' -f $Theme.THEME_ACCENT),
        '# Fondos transparentes: el blur y el color real los aporta el terminal host.',
        'panel_bg = "transparent"',
        'sidebar_bg = "transparent"',
        'active_row_bg = "transparent"',
        'selection_bg = "transparent"',
        'surface0 = "transparent"',
        'surface1 = "transparent"',
        ('surface_dim = "{0}"' -f $Theme.THEME_BORDER),
        'overlay0 = "transparent"',
        'overlay1 = "transparent"',
        ('mauve = "{0}"' -f $Theme.THEME_PINK),
        ('green = "{0}"' -f $Theme.THEME_GREEN),
        ('yellow = "{0}"' -f $Theme.THEME_YELLOW),
        ('red = "{0}"' -f $Theme.THEME_RED),
        ('peach = "{0}"' -f $Theme.THEME_ORANGE)
    ) -join "`n"
    return (Set-DotfilesManagedBlock -Path $Cfg -Header $script:HerdrHeader -Footer $script:HerdrFooter -Body $body -Position 'append')
}

function Invoke-HerdrTheme {
    param([hashtable]$Theme, [hashtable]$Paths)
    $dir = Join-Path $Paths.ConfigRoot 'herdr'
    $cfg = Join-Path $dir 'config.toml'
    if (-not (Test-Path -LiteralPath $dir)) {
        Write-UiStepLog 'herdr no detectado; paso omitido'
        return
    }
    if (-not (Test-Path -LiteralPath $cfg -PathType Leaf)) {
        $base = "[theme]`nname = `"custom`"`nauto_switch = false`n"
        Write-DotfilesFile -Path $cfg -Content $base -Encoding 'utf8' | Out-Null
    }
    if (Set-HerdrCustomBlock -Theme $Theme -Cfg $cfg) {
        $env:THEME_LAYER_HERDR = $cfg
        Write-UiStepLog "herdr aplicado (tema $($Theme.THEME_NAME))"
    } else {
        Write-UiWarn "No se pudo aplicar el bloque de tema a $cfg"
    }
}

function Invoke-NvimTheme {
    param([hashtable]$Theme, [hashtable]$Paths, [string]$RepoDir)
    if (-not (Test-Path -LiteralPath $Paths.NvimDir)) {
        Write-UiStepLog 'nvim no detectado; paso omitido'
        return
    }
    $out = Join-DotfilesPath -Base $Paths.NvimDir -Child 'lua/plugins/bamboo.lua'
    if ((Test-Path -LiteralPath $out -PathType Leaf) -and
        -not (Select-String -LiteralPath $out -SimpleMatch 'Generado por scripts/apply-theme' -Quiet)) {
        Write-UiWarn "$out es manual; no se sobrescribe (borralo para generarlo desde la plantilla)"
        return
    }
    $tpl = Join-DotfilesPath -Base $RepoDir -Child 'config/nvim/bamboo.lua.tpl'
    $content = Get-DotfilesRenderedTemplate -TemplatePath $tpl -Values $Theme
    if ($content -match '\{\{') {
        Write-UiWarn 'Plantilla bamboo.lua con tokens sin resolver; no se escribio'
        return
    }
    Backup-DotfilesFile -Path $out | Out-Null
    $dir = Split-Path -Parent $out
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    Write-DotfilesFile -Path $out -Content ($content + "`n") -Encoding 'utf8' | Out-Null
    $env:THEME_LAYER_NVIM = $out
    Write-UiStepLog "nvim bamboo.lua aplicado (tema $($Theme.THEME_NAME))"
}

# --- OpenCode: escribir el tema en el cli.json instalado ---------------------
# Espejo de check_opencode en apply-theme.sh: antes solo avisaba. No crea el
# archivo y no escribe sobre JSON que no parsea. Ademas sincroniza los
# themes/*.json del repo (bg "transparent" = fondo real del terminal, igual
# que el theme "terminal" de herdr); los JSON de tema no admiten comentarios,
# asi que la marca de gestion es el repo: destino distinto -> backup + copia.
function Sync-OpenCodeThemes {
    param([string]$Repo, [string]$ThemesDir)
    $src = Join-DotfilesPath -Base $Repo -Child 'config/opencode/themes'
    if (-not (Test-Path -LiteralPath $src)) { return }
    if (-not (Test-Path -LiteralPath $ThemesDir)) {
        $base = Split-Path -Parent $ThemesDir
        if (-not (Test-Path -LiteralPath $base)) { return }
        New-Item -ItemType Directory -Force -Path $ThemesDir | Out-Null
    }
    $changed = 0
    foreach ($f in @(Get-ChildItem -LiteralPath $src -Filter '*.json' -File)) {
        $dst = Join-Path $ThemesDir $f.Name
        $same = $false
        if (Test-Path -LiteralPath $dst) {
            $same = (Get-FileHash -Path $f.FullName).Hash -eq (Get-FileHash -Path $dst).Hash
        }
        if ($same) { continue }
        $null = Backup-DotfilesFile -Path $dst
        Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
        $changed = 1
    }
    if ($changed) {
        Write-UiStepLog "OpenCode themes sincronizados (fondo transparente) en $ThemesDir"
    }
}

function Set-OpenCodeTheme {
    param([hashtable]$Theme, [hashtable]$Paths, [string]$RepoDir = $env:REPO_DIR)
    $cli = Join-Path $Paths.OpenCodeDir 'cli.json'
    if (-not (Test-Path -LiteralPath $cli)) { return $true }
    $env:THEME_LAYER_OPENCODE = $cli
    Sync-OpenCodeThemes -Repo $RepoDir -ThemesDir (Join-Path $Paths.OpenCodeDir 'themes')
    $data = Read-DotfilesJson -Path $cli -AsHashtable
    if ($null -eq $data) {
        Write-UiWarn "No se pudo analizar $cli (JSON invalido); no se toco"
        return $false
    }
    $themeObj = $null
    if ((Test-DotfilesKey -Map $data -Key 'theme') -and $data['theme'] -is [System.Collections.IDictionary]) {
        $themeObj = $data['theme']
    } else {
        $themeObj = [ordered]@{}
    }
    if ([string]$themeObj['name'] -eq [string]$Theme.THEME_NAME) { return $true }
    $themeObj['name'] = $Theme.THEME_NAME
    if (-not (Test-DotfilesKey -Map $themeObj -Key 'mode')) { $themeObj['mode'] = 'dark' }
    $data['theme'] = $themeObj
    Backup-DotfilesFile -Path $cli | Out-Null
    Write-DotfilesJson -Path $cli -Object $data | Out-Null
    Write-UiStepLog "OpenCode cli.json: theme.name=$($Theme.THEME_NAME)"
    return $true
}

# --- prompt (oh-my-posh) ----------------------------------------------------

# Reapunta el bloque gestionado a config/oh-my-posh/<THEME_OMP_THEME>.omp.json
# y copia el archivo al directorio de temas del usuario. Sin esto, cambiar de
# tema deja el perfil cargando el prompt del tema anterior hasta re-correr
# bootstrap.ps1.
function Invoke-PromptTheme {
    param([hashtable]$Theme, [hashtable]$Paths)

    $name = $Theme.THEME_OMP_THEME
    if (-not $name) { return $true }
    if ($name -notmatch '^[A-Za-z0-9._-]+$') {
        Write-UiWarn "THEME_OMP_THEME invalido ('$name'); no se toca el prompt"
        return $true
    }

    $dir = Join-DotfilesPath -Base $Paths.Project -Child 'themes/oh-my-posh'
    $dst = Join-Path $dir ("{0}.omp.json" -f $name)
    $src = Join-DotfilesPath -Base $RepoDir -Child ("config/oh-my-posh/{0}.omp.json" -f $name)
    if (Test-Path -LiteralPath $src -PathType Leaf) {
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
        Copy-Item -LiteralPath $src -Destination $dst -Force
    } elseif (-not (Test-Path -LiteralPath $dst -PathType Leaf)) {
        Write-UiWarn "tema de prompt '$name' no esta en el repo ni instalado; se deja el actual"
        return $true
    }

    # Mismo cuerpo que bootstrap.ps1 para que ambos flujos dejen el perfil igual.
    $body = @(
        "`$poshConfig = '$($dst.Replace("'", "''"))'",
        'if (Get-Command oh-my-posh -ErrorAction SilentlyContinue) {',
        '    oh-my-posh init pwsh --config $poshConfig | Invoke-Expression',
        '    # PSReadLine con la paleta del tema (los colores del prompt no',
        '    # dependen del esquema del terminal).',
        "    if (`$env:THEME_GREEN) { try { Set-PSReadLineOption -Colors @{ Command = `$env:THEME_GREEN; Parameter = `$env:THEME_ORANGE; String = `$env:THEME_YELLOW; Comment = `$env:THEME_COMMENT } } catch { } }",
        '}'
    ) -join "`n"

    $r = Set-DotfilesProfileBlock -Kind 'posh' -Body $body
    if ($r.done.Count -gt 0) { Write-UiStepLog "Prompt: $name ($($r.done.Count) perfil(es))" }
    if ($r.failed.Count -gt 0) {
        Write-UiWarn ("perfiles sin bloque de oh-my-posh: " + ($r.failed -join ', '))
        return $false
    }
    return $true
}

# --- ejecucion --------------------------------------------------------------

$rc = 0
if (-not $onlyOne -or $Terminal) { Invoke-TerminalTheme -Theme $theme }
if (-not $onlyOne -or $Alacritty) { Invoke-AlacrittyTheme -Theme $theme -Paths $Paths }
if (-not $onlyOne -or $ProfileOnly) {
    if (-not (Invoke-ProfileTheme -Theme $theme)) { $rc = 1 }
    if (-not (Invoke-PromptTheme -Theme $theme -Paths $Paths)) { $rc = 1 }
}
if (-not $onlyOne -or $GitOnly) { $null = Invoke-GitTheme -Theme $theme -Paths $Paths }
if (-not $onlyOne) {
    Invoke-LazygitTheme -Theme $theme -Paths $Paths -RepoDir $RepoDir
    Invoke-HerdrTheme -Theme $theme -Paths $Paths
    Invoke-NvimTheme -Theme $theme -Paths $Paths -RepoDir $RepoDir
    if (-not (Set-OpenCodeTheme -Theme $theme -Paths $Paths -RepoDir $RepoDir)) { $rc = 1 }
    $null = Write-DotfilesThemeManifest -Theme $theme
    Write-UiStepLog "Tema $($theme.THEME_NAME) aplicado (fuente $($theme.THEME_FONT_FAMILY))"
}
exit $rc
