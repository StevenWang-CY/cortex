/// <reference types="@cloudflare/vitest-plugin/types" />

type RelayEnv = import("../src/index").Env;

declare namespace Cloudflare {
    interface Env extends RelayEnv {}
}

declare module "*?raw" {
    const text: string;
    export default text;
}
