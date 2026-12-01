# Generado por scripts/apply-theme.sh - tema {{THEME_NAME}}. No editar a mano.
# Fuente: config/theme/{{THEME_NAME}}.env via config/tmux/theme.conf.tpl.
# Se sourcea al final de ~/.config/tmux/tmux.conf, pisa cualquier estilo previo.
# Mapeo de roles (precedente config/lazygit/config.yml.tpl): acento ->
# THEME_ACCENT; bg elevado -> THEME_NVIM_BG_LIGHT; seleccion ->
# THEME_SELECTION_BG; apagado -> THEME_COMMENT.
set -g status-style "bg={{THEME_NVIM_BG_LIGHT}},fg={{THEME_FG}}"
set -g status-left "#[bg={{THEME_ACCENT}},fg={{THEME_BG}},bold] #S #[bg={{THEME_NVIM_BG_LIGHT}},fg={{THEME_ACCENT}}] "
set -g status-right "#[fg={{THEME_COMMENT}}]%Y-%m-%d #[fg={{THEME_CYAN}}]%H:%M #[bg={{THEME_ACCENT}},fg={{THEME_BG}},bold] #h "
set -g window-status-format "#[fg={{THEME_COMMENT}}] #I:#W "
set -g window-status-current-format "#[bg={{THEME_SELECTION_BG}},fg={{THEME_ACCENT}},bold] #I:#W "
set -g window-status-separator ""
set -g pane-border-style "fg={{THEME_BORDER}}"
set -g pane-active-border-style "fg={{THEME_ACCENT}}"
set -g message-style "bg={{THEME_SELECTION_BG}},fg={{THEME_FG}}"
set -g message-command-style "bg={{THEME_SELECTION_BG}},fg={{THEME_FG}}"
set -g mode-style "bg={{THEME_ACCENT}},fg={{THEME_BG}}"
set -g clock-mode-colour "{{THEME_ACCENT}}"
set -g display-panes-active-colour "{{THEME_ACCENT}}"
set -g display-panes-colour "{{THEME_BORDER}}"
