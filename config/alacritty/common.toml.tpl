# Generado por scripts/apply-theme.sh desde el tema activo (config/theme/*.env).
# Tema: {{THEME_NAME}}. No editar a mano: se regenera en cada instalacion.
# Referencia: https://github.com/alacritty/alacritty/blob/master/extra/alacritty.toml

# Transparencia: la opacidad la define el tema (THEME_ALACRITTY_OPACITY,
# 0.0-1.0) solo en Linux/WSL; requiere compositor, sin el suyo Alacritty la
# ignora. En Windows esta capa fuerza 1.0 (sin blur, fondo solido del tema).
[window]
opacity = {{THEME_ALACRITTY_OPACITY}}

[font]
size = {{THEME_FONT_SIZE}}

[font.normal]
family = "{{THEME_FONT_FAMILY}}"

[font.bold]
family = "{{THEME_FONT_FAMILY}}"
style = "Bold"

[font.italic]
family = "{{THEME_FONT_FAMILY}}"
style = "Italic"

[font.bold_italic]
family = "{{THEME_FONT_FAMILY}}"
style = "Bold Italic"

[colors.primary]
background = '{{THEME_BG}}'
foreground = '{{THEME_FG}}'

[colors.cursor]
text   = '{{THEME_BG}}'
cursor = '{{THEME_CURSOR}}'

[colors.vi_mode_cursor]
text   = '{{THEME_BG}}'
cursor = '{{THEME_CURSOR}}'

[colors.search.matches]
foreground = '{{THEME_BG}}'
background = '{{THEME_YELLOW}}'

[colors.search.focused_match]
foreground = '{{THEME_BG}}'
background = '{{THEME_RED}}'

[colors.footer_bar]
foreground = '{{THEME_BG}}'
background = '{{THEME_FG}}'

[colors.selection]
text       = '{{THEME_SELECTION_FG}}'
background = '{{THEME_SELECTION_BG}}'

[colors.normal]
black   = '{{THEME_BLACK_DARKER}}'
red     = '{{THEME_RED}}'
green   = '{{THEME_GREEN}}'
yellow  = '{{THEME_YELLOW}}'
blue    = '{{THEME_PURPLE}}'
magenta = '{{THEME_PINK}}'
cyan    = '{{THEME_CYAN}}'
white   = '{{THEME_FG}}'

[colors.bright]
black   = '{{THEME_BRIGHT_BLACK}}'
red     = '{{THEME_BRIGHT_RED}}'
green   = '{{THEME_BRIGHT_GREEN}}'
yellow  = '{{THEME_BRIGHT_YELLOW}}'
blue    = '{{THEME_BRIGHT_BLUE}}'
magenta = '{{THEME_BRIGHT_MAGENTA}}'
cyan    = '{{THEME_BRIGHT_CYAN}}'
white   = '{{THEME_BRIGHT_WHITE}}'
