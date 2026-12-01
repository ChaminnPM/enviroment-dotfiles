# Generado por scripts/apply-theme.sh - tema {{THEME_NAME}}. No editar a mano.
# Fuente: config/theme/{{THEME_NAME}}.env via config/lazygit/config.yml.tpl.
# Roles: activeBorder/cherryFg = THEME_ACCENT (regla de acento de la guia de
# draculatheme; el config de dracula/lazygit usa pink, pero se unifica con el
# resto de capas). searchingActive = naranja (warning), sin verde.
gui:
  nerdFontsVersion: "3"
  theme:
    activeBorderColor:
      - "{{THEME_ACCENT}}"
      - bold
    inactiveBorderColor:
      - "{{THEME_BORDER}}"
    searchingActiveBorderColor:
      - "{{THEME_ORANGE}}"
      - bold
    optionsTextColor:
      - "{{THEME_PURPLE}}"
    selectedLineBgColor:
      - "{{THEME_SELECTION_BG}}"
    inactiveViewSelectedLineBgColor:
      - "{{THEME_NVIM_BG_LIGHT}}"
    cherryPickedCommitBgColor:
      - "{{THEME_BORDER}}"
    cherryPickedCommitFgColor:
      - "{{THEME_ACCENT}}"
    markedBaseCommitBgColor:
      - "{{THEME_DIFF_DELETE_BG}}"
    markedBaseCommitFgColor:
      - "{{THEME_YELLOW}}"
    unstagedChangesColor:
      - "{{THEME_RED}}"
    defaultFgColor:
      - "{{THEME_FG}}"
