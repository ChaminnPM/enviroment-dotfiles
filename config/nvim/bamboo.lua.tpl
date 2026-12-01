-- Generado por scripts/apply-theme.sh - tema {{THEME_NAME}}. No editar a mano.
-- Fuente: config/theme/{{THEME_NAME}}.env via config/nvim/bamboo.lua.tpl.
-- Personalizaciones de highlights van en la plantilla, no en el archivo
-- generado (apply-theme omite los bamboo.lua sin el header "Generado por").
-- "colors" y "highlights" son los puntos de extension soportados por bamboo
-- (lua/bamboo/colors.lua y lua/bamboo/highlights.lua).

-- Fondo semitransparente de virtual text: mezcla un rol con el fondo. Los
-- hex artesanales del tema jade salen recalculados para cualquier paleta.
local function blend(fg, bg, w)
  local function rgb(h)
    return tonumber(h:sub(2, 3), 16), tonumber(h:sub(4, 5), 16), tonumber(h:sub(6, 7), 16)
  end
  local r1, g1, b1 = rgb(fg)
  local r2, g2, b2 = rgb(bg)
  return string.format('#%02x%02x%02x', r1 * w + r2 * (1 - w), g1 * w + g2 * (1 - w), b1 * w + b2 * (1 - w))
end

-- El nombre de la tabla es historico: "jade" = paleta del tema activo.
local jade = {
  -- superficies: roles de fondo del tema
  contrast = "{{THEME_BLACK_DARKER}}", -- darker_background
  inverse = "{{THEME_BRIGHT_WHITE}}",  -- bright_foreground
  bg0 = "{{THEME_BG}}",                -- background
  bg1 = "{{THEME_NVIM_BG_LIGHT}}",     -- lighter_background
  bg2 = "{{THEME_SELECTION_BG}}",      -- selection (tinte suave)
  bg3 = "{{THEME_BORDER}}",            -- borde (darkBg3, el mismo de OpenCode/herdr)
  bg_d = "{{THEME_NVIM_BG_D}}",        -- dark_background

  -- texto
  fg = "{{THEME_FG}}",
  grey = "{{THEME_COMMENT}}",           -- muted
  light_grey = "{{THEME_NVIM_LIGHT_GREY}}", -- dark_foreground

  -- ANSI del tema (purple = magenta, como en la paleta del terminal)
  red = "{{THEME_RED}}",
  green = "{{THEME_GREEN}}",
  yellow = "{{THEME_YELLOW}}",
  blue = "{{THEME_PURPLE}}",
  purple = "{{THEME_PINK}}",
  cyan = "{{THEME_CYAN}}",
  orange = "{{THEME_ORANGE}}",
  coral = "{{THEME_BRIGHT_RED}}",
  light_blue = "{{THEME_BRIGHT_BLUE}}",
  bright_purple = "{{THEME_BRIGHT_MAGENTA}}",
  bg_blue = "{{THEME_PURPLE}}",
  bg_yellow = "{{THEME_BRIGHT_YELLOW}}",

  -- diffs: tinte de green/red/blue sobre bg
  diff_add = "{{THEME_DIFF_ADD_BG}}",
  diff_delete = "{{THEME_DIFF_DELETE_BG}}",
  diff_change = "{{THEME_DIFF_CHANGE_BG}}",
  diff_text = "{{THEME_DIFF_TEXT_BG}}",
}

return {
  {
    "ribru17/bamboo.nvim",
    priority = 1000,
    opts = {
      colors = jade,
      -- Alinea syntax y UI al mapeo del tema (opencode/dircolors), evitando
      -- rojos/azules/cyan/naranjas de fabrica donde el tema usa otros tonos.
      highlights = {
        -- sintaxis: mismo mapeo que opencode theme (variable=fg, type=green, number=purple)
        Identifier = { fg = jade.fg },
        ["@variable"] = { fg = jade.fg },
        ["@variable.builtin"] = { fg = jade.fg },
        ["@variable.parameter"] = { fg = jade.fg },
        ["@variable.parameter.builtin"] = { fg = jade.fg },
        ["@variable.member"] = { fg = jade.fg },
        ["@lsp.type.variable"] = { fg = jade.fg },
        ["@lsp.type.parameter"] = { fg = jade.fg },
        Constant = { fg = jade.purple },
        ["@constant"] = { fg = jade.purple },
        ["@constant.builtin"] = { fg = jade.purple },
        ["@number"] = { fg = jade.purple },
        ["@boolean"] = { fg = jade.purple },
        Type = { fg = jade.green },
        ["@type"] = { fg = jade.green },
        ["@type.builtin"] = { fg = jade.green },
        Special = { fg = jade.yellow },
        ["@punctuation.special"] = { fg = jade.yellow },
        ["@string.special"] = { fg = jade.yellow },
        Operator = { fg = jade.yellow },

        -- directorios / diffs / mensajes
        Directory = { fg = jade.green },
        Added = { fg = jade.green },
        Changed = { fg = jade.blue },
        Removed = { fg = jade.red },
        OkMsg = { fg = jade.green },

        -- explorer/snacks picker (LazyVim default)
        SnacksPicker = { fg = jade.fg, bg = jade.bg0 },
        SnacksPickerBorder = { fg = jade.bg3, bg = jade.bg0 },
        SnacksPickerTitle = { fg = jade.bg0, bg = jade.green, bold = true },
        SnacksPickerPreviewTitle = { fg = jade.bg0, bg = jade.cyan, bold = true },
        SnacksPickerPrompt = { fg = jade.green },
        SnacksPickerMatch = { fg = jade.orange, bold = true },
        SnacksPickerDir = { fg = jade.grey },
        SnacksPickerDirectory = { fg = jade.green },
        SnacksPickerFile = { fg = jade.fg },
        SnacksPickerPathHidden = { fg = jade.grey },
        SnacksPickerPathIgnored = { fg = jade.grey },
        SnacksPickerGitStatusUntracked = { fg = jade.grey },
        SnacksPickerGitStatusIgnored = { fg = jade.grey },
        SnacksPickerGitStatusModified = { fg = jade.yellow },
        SnacksPickerGitStatusAdded = { fg = jade.green },
        SnacksPickerGitStatusDeleted = { fg = jade.red },
        SnacksPickerGitStatusRenamed = { fg = jade.blue },
        SnacksPickerGitStatusStaged = { fg = jade.green },
        SnacksPickerDimmed = { fg = jade.grey },
        SnacksPickerRow = { fg = jade.grey },
        SnacksPickerCol = { fg = jade.grey },
        SnacksPickerTree = { fg = jade.bg3 },
        SnacksPickerIndent = { fg = jade.bg3 },
        SnacksPickerIcon = { fg = jade.cyan },
        SnacksPickerIconDirectory = { fg = jade.green },
        SnacksPickerIconFile = { fg = jade.fg },
        SnacksIndent = { fg = jade.bg2 },
        SnacksIndentScope = { fg = jade.bg3 },
        SnacksDashboardHeader = { fg = jade.green },
        SnacksDashboardFooter = { fg = jade.grey },
        SnacksDashboardIcon = { fg = jade.cyan },
        SnacksDashboardKey = { fg = jade.orange },
        SnacksDashboardDesc = { fg = jade.fg },
        SnacksDashboardSpecial = { fg = jade.purple },
        SnacksNormal = { fg = jade.fg, bg = jade.bg0 },
        SnacksNormalNC = { fg = jade.fg, bg = jade.bg0 },
        SnacksBorder = { fg = jade.bg3 },
        SnacksPickerInput = { fg = jade.fg, bg = jade.bg1 },
        SnacksPickerInputBorder = { fg = jade.bg3, bg = jade.bg1 },
        SnacksPickerInputTitle = { fg = jade.bg0, bg = jade.green, bold = true },
        SnacksPickerList = { fg = jade.fg, bg = jade.bg0 },
        SnacksPickerListCursorLine = { bg = jade.bg2 },
        SnacksPickerPreview = { fg = jade.fg, bg = jade.bg0 },
        SnacksPickerPreviewBorder = { fg = jade.bg3, bg = jade.bg0 },
        SnacksPickerBoxBorder = { fg = jade.bg3, bg = jade.bg0 },
        SnacksPickerBoxTitle = { fg = jade.bg0, bg = jade.green, bold = true },
        SnacksNotifierInfo = { fg = jade.cyan },
        SnacksNotifierWarn = { fg = jade.yellow },
        SnacksNotifierError = { fg = jade.red },
        SnacksNotifierDebug = { fg = jade.grey },
        SnacksNotifierTrace = { fg = jade.purple },

        -- mini.icons: paleta del tema
        MiniIconsAzure = { fg = jade.green },
        MiniIconsBlue = { fg = jade.blue },
        MiniIconsCyan = { fg = jade.cyan },
        MiniIconsGreen = { fg = jade.green },
        MiniIconsGrey = { fg = jade.light_grey },
        MiniIconsOrange = { fg = jade.orange },
        MiniIconsPurple = { fg = jade.purple },
        MiniIconsRed = { fg = jade.red },
        MiniIconsYellow = { fg = jade.yellow },

        -- neo-tree / nvim-tree por si se habilitan
        NeoTreeDirectoryName = { fg = jade.green },
        NeoTreeDirectoryIcon = { fg = jade.green },
        NeoTreeRootName = { fg = jade.green, bold = true },
        NeoTreeFileName = { fg = jade.fg },
        NeoTreeGitModified = { fg = jade.yellow },
        NeoTreeGitUntracked = { fg = jade.grey },
        NeoTreeGitDeleted = { fg = jade.red },
        NeoTreeGitAdded = { fg = jade.green },
        NvimTreeFolderName = { fg = jade.green },
        NvimTreeFolderIcon = { fg = jade.green },
        NvimTreeOpenedFolderName = { fg = jade.green, bold = true },
        NvimTreeRootFolder = { fg = jade.green, bold = true },
        NvimTreeSpecialFile = { fg = jade.yellow },
        NvimTreeIndentMarker = { fg = jade.bg3 },

        -- off-palette / rainbows / virtual text -> roles del tema
        ["@comment.warning.gitcommit"] = { bg = blend(jade.yellow, jade.bg0, 0.12) },
        ["@lsp.typemod.parameter.mutable"] = { fg = jade.orange },
        ["@lsp.typemod.parameter.readonly"] = { fg = jade.fg },
        ["@lsp.typemod.property.readonly"] = { fg = jade.green },
        ["@lsp.typemod.variable.global"] = { fg = jade.coral },
        ["@lsp.typemod.variable.mutable"] = { fg = jade.fg },
        ["@markup.heading.1"] = { fg = jade.red },
        ["@markup.heading.2"] = { fg = jade.orange },
        ["@markup.heading.3"] = { fg = jade.yellow },
        ["@markup.heading.4"] = { fg = jade.green },
        ["@markup.heading.5"] = { fg = jade.cyan },
        ["@markup.heading.6"] = { fg = jade.blue },
        ["@string.documentation"] = { fg = jade.green },
        AerialOperatorIcon = { fg = jade.yellow },
        BlinkCmpKindOperator = { fg = jade.yellow },
        CmpItemKindOperator = { fg = jade.yellow },
        ColorColumn = { bg = jade.bg1 },
        DashboardFooter = { fg = jade.grey },
        DiagnosticVirtualTextError = { bg = blend(jade.red, jade.bg0, 0.12) },
        DiagnosticVirtualTextHint = { bg = blend(jade.purple, jade.bg0, 0.12) },
        DiagnosticVirtualTextInfo = { bg = blend(jade.cyan, jade.bg0, 0.12) },
        DiagnosticVirtualTextWarn = { bg = blend(jade.yellow, jade.bg0, 0.12) },
        DropBarMenuCurrentContext = { fg = jade.orange },
        FloatShadow = { bg = jade.bg_d },
        FloatShadowThrough = { bg = jade.bg_d },
        GitGraphBranch1 = { fg = jade.red },
        GitGraphBranch2 = { fg = jade.orange },
        GitGraphBranch3 = { fg = jade.yellow },
        GitGraphBranch4 = { fg = jade.green },
        GitGraphBranch5 = { fg = jade.blue },
        HopNextKey2 = { fg = jade.light_blue },
        IndentBlanklineIndent1 = { fg = jade.blue },
        IndentBlanklineIndent2 = { fg = jade.green },
        IndentBlanklineIndent3 = { fg = jade.cyan },
        IndentBlanklineIndent5 = { fg = jade.purple },
        IndentBlanklineIndent6 = { fg = jade.red },
        LspDiagnosticsVirtualTextError = { bg = blend(jade.red, jade.bg0, 0.12) },
        LspDiagnosticsVirtualTextHint = { bg = blend(jade.purple, jade.bg0, 0.12) },
        LspDiagnosticsVirtualTextInformation = { bg = blend(jade.cyan, jade.bg0, 0.12) },
        LspDiagnosticsVirtualTextWarning = { bg = blend(jade.yellow, jade.bg0, 0.12) },
        MiniStarterFooter = { fg = jade.grey },
        ModeMsg = { fg = jade.cyan },
        NavicIconsOperator = { fg = jade.yellow },
        NvimTreeImageFile = { fg = jade.purple },
        PmenuShadow = { bg = jade.bg_d },
        PmenuShadowThrough = { bg = jade.bg_d },
        RainbowDelimiterBlue = { fg = jade.blue },
        RainbowDelimiterCyan = { fg = jade.cyan },
        RainbowDelimiterGreen = { fg = jade.green },
        RainbowDelimiterOrange = { fg = jade.orange },
        RainbowDelimiterRed = { fg = jade.red },
        RainbowDelimiterViolet = { fg = jade.purple },
        RainbowDelimiterYellow = { fg = jade.yellow },
        RedrawDebugClear = { bg = blend(jade.yellow, jade.bg0, 0.12) },
        RedrawDebugComposed = { bg = blend(jade.green, jade.bg0, 0.12) },
        RedrawDebugRecompose = { bg = blend(jade.red, jade.bg0, 0.12) },
        TSRainbowBlue = { fg = jade.blue },
        TSRainbowCyan = { fg = jade.cyan },
        TSRainbowGreen = { fg = jade.green },
        TSRainbowOrange = { fg = jade.orange },
        TSRainbowRed = { fg = jade.red },
        TSRainbowViolet = { fg = jade.purple },
        TSRainbowYellow = { fg = jade.yellow },
        htmlH1 = { fg = jade.red },
        htmlH2 = { fg = jade.orange },
        htmlH3 = { fg = jade.yellow },
        htmlH4 = { fg = jade.green },
        htmlH5 = { fg = jade.cyan },
        htmlH6 = { fg = jade.blue },
        markdownH1 = { fg = jade.red },
        markdownH1Delimiter = { fg = jade.red },
        markdownH2 = { fg = jade.orange },
        markdownH2Delimiter = { fg = jade.orange },
        markdownH3 = { fg = jade.yellow },
        markdownH3Delimiter = { fg = jade.yellow },
        markdownH4 = { fg = jade.green },
        markdownH4Delimiter = { fg = jade.green },
        markdownH5 = { fg = jade.cyan },
        markdownH5Delimiter = { fg = jade.cyan },
        markdownH6 = { fg = jade.blue },
        markdownH6Delimiter = { fg = jade.blue },
        rainbowcol1 = { fg = jade.red },
        rainbowcol2 = { fg = jade.yellow },
        rainbowcol3 = { fg = jade.blue },
        rainbowcol4 = { fg = jade.orange },
        rainbowcol5 = { fg = jade.green },
        rainbowcol6 = { fg = jade.purple },
        rainbowcol7 = { fg = jade.cyan },
        NvimFigureBrace = { fg = jade.red, bg = jade.bg0 },
        NvimInternalError = { fg = jade.bg0, bg = jade.red },
        NvimInvalidSingleQuotedUnknownEscape = { fg = jade.red },
        NvimSingleQuotedUnknownEscape = { fg = jade.red },
      },
    },
  },
  {
    "LazyVim/LazyVim",
    opts = {
      colorscheme = "bamboo",
    },
  },
  {
    "nvim-lualine/lualine.nvim",
    opts = {
      options = {
        theme = "bamboo",
      },
    },
  },
  {
    "akinsho/bufferline.nvim",
    opts = {
      options = {
        separator_style = "thin",
        indicator = { style = "icon" },
      },
      highlights = {
        fill = { bg = "{{THEME_NVIM_BG_D}}" },
        background = { fg = "{{THEME_COMMENT}}", bg = "{{THEME_NVIM_BG_D}}" },
        buffer_selected = { fg = "{{THEME_FG}}", bg = "{{THEME_BG}}", bold = true, italic = false },
        buffer_visible = { fg = "{{THEME_NVIM_LIGHT_GREY}}", bg = "{{THEME_BG}}" },
        separator = { fg = "{{THEME_NVIM_BG_D}}", bg = "{{THEME_NVIM_BG_D}}" },
        separator_selected = { fg = "{{THEME_NVIM_BG_D}}", bg = "{{THEME_BG}}" },
        separator_visible = { fg = "{{THEME_NVIM_BG_D}}", bg = "{{THEME_BG}}" },
        indicator_selected = { fg = "{{THEME_ACCENT}}", bg = "{{THEME_BG}}" },
        modified = { fg = "{{THEME_GREEN}}", bg = "{{THEME_NVIM_BG_D}}" },
        modified_selected = { fg = "{{THEME_GREEN}}", bg = "{{THEME_BG}}" },
        modified_visible = { fg = "{{THEME_GREEN}}", bg = "{{THEME_BG}}" },
        close_button = { fg = "{{THEME_COMMENT}}", bg = "{{THEME_NVIM_BG_D}}" },
        close_button_selected = { fg = "{{THEME_RED}}", bg = "{{THEME_BG}}" },
        close_button_visible = { fg = "{{THEME_NVIM_LIGHT_GREY}}", bg = "{{THEME_BG}}" },
        tab = { fg = "{{THEME_COMMENT}}", bg = "{{THEME_NVIM_BG_D}}" },
        tab_selected = { fg = "{{THEME_FG}}", bg = "{{THEME_NVIM_BG_LIGHT}}" },
        tab_separator = { fg = "{{THEME_NVIM_BG_D}}", bg = "{{THEME_NVIM_BG_D}}" },
        tab_separator_selected = { fg = "{{THEME_NVIM_BG_D}}", bg = "{{THEME_NVIM_BG_LIGHT}}" },
      },
    },
  },
}
