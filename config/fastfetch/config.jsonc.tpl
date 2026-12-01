// Generado por scripts/apply-theme.sh - tema {{THEME_NAME}}. No editar a mano.
// Fuente: config/theme/{{THEME_NAME}}.env via config/fastfetch/config.jsonc.tpl.
// Roles: keys/acento -> THEME_ACCENT; titulo -> THEME_PURPLE; salida ->
// THEME_FG; separador -> THEME_COMMENT; logo 1..6 = los seis colores de marca
// del tema en el orden de dracula (accento, pink, cyan, orange, green,
// yellow; no hay un fastfetch dracula unico, se sigue ese orden comun).
{
  "$schema": "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json",
  "display": {
    "color": {
      "keys": "{{THEME_ACCENT}}",
      "title": "{{THEME_PURPLE}}",
      "output": "{{THEME_FG}}",
      "separator": "{{THEME_COMMENT}}"
    }
  },
  "logo": {
    "color": {
      "1": "{{THEME_ACCENT}}",
      "2": "{{THEME_PINK}}",
      "3": "{{THEME_CYAN}}",
      "4": "{{THEME_ORANGE}}",
      "5": "{{THEME_GREEN}}",
      "6": "{{THEME_YELLOW}}"
    }
  }
}
