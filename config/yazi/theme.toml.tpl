# Generado por scripts/apply-theme.sh - tema {{THEME_NAME}}. No editar a mano.
# Fuente: config/theme/{{THEME_NAME}}.env via config/yazi/theme.toml.tpl.
# Roles (como config/lazygit/config.yml.tpl): acento -> THEME_ACCENT; enfasis
# secundario -> THEME_ACCENT_2; bg elevado -> THEME_NVIM_BG_LIGHT; bordes ->
# THEME_BORDER; apagado -> THEME_COMMENT. Green solo en roles semanticos de
# exito; los marcadores de seleccion y el modo select usan acento (en dracula
# el flavor dracula/yazi pinta mode_normal/bordes de purple).
[mgr]
cwd = { fg = "{{THEME_CYAN}}" }
hovered = { fg = "{{THEME_BG}}", bg = "{{THEME_ACCENT}}", bold = true }
preview_hovered = { underline = true }
find_keyword = { fg = "{{THEME_YELLOW}}", bold = true }
find_position = { fg = "{{THEME_PINK}}", bg = "reset", italic = true }
marker_selected = { fg = "{{THEME_ACCENT}}", bg = "{{THEME_ACCENT}}" }
marker_copied = { fg = "{{THEME_YELLOW}}", bg = "{{THEME_YELLOW}}" }
marker_cut = { fg = "{{THEME_RED}}", bg = "{{THEME_RED}}" }
tab_active = { fg = "{{THEME_BG}}", bg = "{{THEME_ACCENT}}" }
tab_inactive = { fg = "{{THEME_FG}}", bg = "{{THEME_NVIM_BG_LIGHT}}" }
border_symbol = "│"
border_style = { fg = "{{THEME_BORDER}}" }

[status]
separator_open = ""
separator_close = ""
mode_normal = { fg = "{{THEME_BG}}", bg = "{{THEME_ACCENT}}", bold = true }
mode_select = { fg = "{{THEME_BG}}", bg = "{{THEME_ACCENT_2}}", bold = true }
mode_unset = { fg = "{{THEME_BG}}", bg = "{{THEME_PINK}}", bold = true }
progress_label = { fg = "{{THEME_FG}}", bold = true }
progress_normal = { fg = "{{THEME_ACCENT}}", bg = "{{THEME_NVIM_BG_LIGHT}}" }
progress_error = { fg = "{{THEME_RED}}", bg = "{{THEME_NVIM_BG_LIGHT}}" }

[input]
border = { fg = "{{THEME_ACCENT}}" }
title = { fg = "{{THEME_FG}}" }
value = { fg = "{{THEME_FG}}" }
selected = { reversed = true }

[pick]
border = { fg = "{{THEME_ACCENT}}" }
active = { fg = "{{THEME_PINK}}", bold = true }

[which]
mask = { bg = "{{THEME_NVIM_BG_LIGHT}}" }
cand = { fg = "{{THEME_CYAN}}" }
rest = { fg = "{{THEME_COMMENT}}" }
desc = { fg = "{{THEME_PINK}}" }
separator_style = { fg = "{{THEME_BORDER}}" }

[cmp]
border = { fg = "{{THEME_ACCENT}}" }

[tasks]
border = { fg = "{{THEME_ACCENT}}" }
