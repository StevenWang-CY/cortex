/** Every test has an empty home folder. None may read the key, or anything else, of whoever runs it. */
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll } from "vitest";

const home = mkdtempSync(path.join(tmpdir(), "cortex-home-"));
process.env.HOME = home;
afterAll(() => rmSync(home, { recursive: true, force: true }));
