/**
 * What one connection may ask of the relay. Macs that are well never notice.
 *
 * `cortex/link/server.py` has the same limits and gives the reasons. The one per
 * address is in `wrangler.jsonc`, because only Cloudflare can count visits.
 */

/** A shorter door key is guessed. */
export const SHORTEST_KEY = 16;

/** Whoever has not said by then who they are, and in so few words, never will. */
export const HELLO_MS = 10_000;
export const HELLO_CHARS = 4 * 1024;

/** How many things a letter may consist of. */
export const MOST_PARTS = 1_000;

/** What one connection may say. Whoever has more to say goes on when they return. */
export const LETTERS_A_MINUTE = 3_000;
export const CHARS_A_MINUTE = 32 * 1024 * 1024;

/** What may wait for a connection that does not read. */
export const UNREAD_CHARS = 8 * 1024 * 1024;

/** All connections to one link at a time. Its Macs need one each, so at most eight. */
export const LINES_A_LINK = 32;
