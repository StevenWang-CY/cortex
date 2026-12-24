/** What somebody does in the window of the editor, or what the page of its panel has to say. */
export type Order =
    /** Its clocks are ahead by so many milliseconds. */
    | { readonly does: "time"; readonly ahead: number }
    | { readonly does: "panel"; readonly message: unknown }
    /** This file, which lies in the folder that is open, with the cursor in this line. */
    | { readonly does: "opens"; readonly file: string; readonly line: number }
    /** A language server has found an error in the file in front. */
    | { readonly does: "finds"; readonly message: string; readonly line: number; readonly code: string }
    | { readonly does: "solves" }
    | { readonly does: "saves" }
    /** A command in the terminal has ended with this code. */
    | { readonly does: "ran"; readonly code: number }
    /** The window has the keyboard, or has it no more. */
    | { readonly does: "focus"; readonly on: boolean }
    | { readonly does: "look" };

/** What somebody sees of the editor beside the panel, and what it has in its log. */
export interface Seen {
    readonly files: string;
    readonly bar: readonly { readonly text: string; readonly tooltip: string }[];
    /** There should never be one. */
    readonly boxes: readonly string[];
    readonly log: readonly string[];
}

/** What the program says of itself, a line at a time. */
export type Said =
    /** The document of the panel. It is there, and the extension runs. */
    | { readonly up: string }
    /** A message to the page of the panel. */
    | { readonly picture: unknown }
    /** Somebody wants the app to be opened. Nobody does that here. */
    | { readonly opens: true }
    | { readonly id: number; readonly done: unknown }
    | { readonly id: number; readonly failed: string };
