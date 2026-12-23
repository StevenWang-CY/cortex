import { vi } from "vitest";

/** Wait until this holds. A busy machine may need long; it costs nothing where things go well. */
export const soon = <T>(check: () => T): Promise<T> => vi.waitFor(check, { timeout: 8_000, interval: 10 });
