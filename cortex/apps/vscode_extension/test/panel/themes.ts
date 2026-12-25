/**
 * What VS Code 1.148 tells a page in the side bar about the theme, as far as the
 * panel asks: in its own six themes, and in Solarized, where the bright yellow
 * of the terminal is a grey.
 */
interface Theme {
    /** The classes of the page's body. */
    readonly body: string;
    readonly colours: Readonly<Record<string, string>>;
}

const LIGHT = { "terminal-ansiYellow": "#949800", "terminal-ansiBrightYellow": "#b5ba00" };
const DARK = { "terminal-ansiYellow": "#e5e510", "terminal-ansiBrightYellow": "#f5f543" };
const SOLARIZED = { "terminal-ansiYellow": "#b58900", "terminal-ansiBrightYellow": "#657b83" };

export const THEMES = {
    "Light 2026": { body: "vscode-light", colours: {
        ...LIGHT, foreground: "#202020", "sideBar-foreground": "#202020", descriptionForeground: "#606060", "sideBar-background": "#FAFAFD",
        "widget-border": "#E2E2E5", "panel-border": "#F0F1F2", errorForeground: "#ad0707", focusBorder: "#0069CC",
    } },
    "Dark 2026": { body: "vscode-dark", colours: {
        ...DARK, foreground: "#bfbfbf", "sideBar-foreground": "#bfbfbf", descriptionForeground: "#8C8C8C", "sideBar-background": "#191A1B",
        "widget-border": "#2A2B2C", "panel-border": "#2A2B2C", errorForeground: "#f48771", focusBorder: "#3994BCB3",
    } },
    "Light Modern": { body: "vscode-light", colours: {
        ...LIGHT, foreground: "#3B3B3B", "sideBar-foreground": "#3B3B3B", descriptionForeground: "#3B3B3B", "sideBar-background": "#F8F8F8",
        "widget-border": "#E5E5E5", "panel-border": "#E5E5E5", errorForeground: "#F85149", focusBorder: "#005FB8",
    } },
    "Dark Modern": { body: "vscode-dark", colours: {
        ...DARK, foreground: "#CCCCCC", "sideBar-foreground": "#CCCCCC", descriptionForeground: "#9D9D9D", "sideBar-background": "#181818",
        "widget-border": "#313131", "panel-border": "#2B2B2B", errorForeground: "#F85149", focusBorder: "#0078D4",
    } },
    "High Contrast Light": { body: "vscode-high-contrast-light vscode-high-contrast", colours: {
        ...LIGHT, foreground: "#292929", descriptionForeground: "#292929B3", "sideBar-background": "#FFFFFF",
        "widget-border": "#0F4A85", "panel-border": "#0F4A85", errorForeground: "#B5200D", focusBorder: "#006BBD",
    } },
    "High Contrast": { body: "vscode-high-contrast", colours: {
        "terminal-ansiYellow": "#cdcd00", "terminal-ansiBrightYellow": "#ffff00",
        foreground: "#FFFFFF", descriptionForeground: "#FFFFFFB3", "sideBar-background": "#000000",
        "widget-border": "#6FC3DF", "panel-border": "#6FC3DF", errorForeground: "#F48771", focusBorder: "#F38518",
    } },
    "Solarized Light": { body: "vscode-light", colours: {
        ...SOLARIZED, foreground: "#616161", descriptionForeground: "#717171", "sideBar-background": "#EEE8D5",
        "panel-border": "#DDD6C1", errorForeground: "#A1260D", focusBorder: "#b49471",
    } },
    "Solarized Dark": { body: "vscode-dark", colours: {
        ...SOLARIZED, foreground: "#CCCCCC", descriptionForeground: "#CCCCCCB3", "sideBar-background": "#00212B",
        "panel-border": "#2b2b4a", errorForeground: "#ffeaea", focusBorder: "#2AA19899",
    } },
} satisfies Record<string, Theme>;

export type ThemeName = keyof typeof THEMES;
/** Those that VS Code brings as its own. The text in them can be read; in others that is up to whoever made them. */
export const DEFAULTS = (Object.keys(THEMES) as ThemeName[]).filter((name) => !name.startsWith("Solarized"));

/** The style VS Code puts into every such page, before anything the page has itself. */
export const STYLE = `@layer vscode-default {
    html { scrollbar-color: var(--vscode-scrollbarSlider-background) var(--vscode-editor-background); }
    body {
        overscroll-behavior-x: none; background-color: transparent; color: var(--vscode-editor-foreground);
        font-family: var(--vscode-font-family); font-weight: var(--vscode-font-weight); font-size: var(--vscode-font-size);
        margin: 0; padding: 0 20px;
    }
    a { color: var(--vscode-textLink-foreground); }
    a:hover { color: var(--vscode-textLink-activeForeground); }
    a:focus, input:focus, select:focus, textarea:focus { outline: 1px solid -webkit-focus-ring-color; outline-offset: -1px; }
    ::-webkit-scrollbar { width: 10px; height: 10px; }
}`;
