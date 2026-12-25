import { rmSync } from "node:fs";
import { vi } from "vitest";

/** Wait until this holds. A busy machine may need long; it costs nothing where things go well. */
export const soon = <T>(check: () => T): Promise<T> => vi.waitFor(check, { timeout: 8_000, interval: 10 });

/** Throw a folder away. A window that was only just closed may still be writing its journal there. */
export const remove = (folder: string): void => rmSync(folder, { recursive: true, force: true, maxRetries: 10 });
