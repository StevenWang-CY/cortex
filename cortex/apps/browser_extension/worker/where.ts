/**
 * Where the parts of Cortex are found on this Mac. The numbers are those of
 * `cortex/libs/config/ports.py`.
 *
 * A build for tests stands apart: other ports and another native host, so that
 * no test can ever reach the Cortex somebody is using. `build.mjs` says which.
 */
const FIRST = APART || 9472;

export const API = `http://127.0.0.1:${FIRST}`;
export const SOCKET = `ws://127.0.0.1:${FIRST + 1}`;
export const NATIVE_HOST = APART ? "com.cortex.launcher.test" : "com.cortex.launcher";
