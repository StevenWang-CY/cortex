/**
 * Where the parts of Cortex are found on this Mac. The numbers are those of
 * `cortex/libs/config/ports.py`.
 *
 * A build for tests stands apart: other ports and another native host, so that
 * no test can ever reach the Cortex somebody is using.
 */
const SHIFT = APART ? 10_000 : 0;

export const API = `http://127.0.0.1:${9472 + SHIFT}`;
export const SOCKET = `ws://127.0.0.1:${9473 + SHIFT}`;
export const NATIVE_HOST = APART ? "com.cortex.launcher.test" : "com.cortex.launcher";
