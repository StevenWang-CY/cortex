/// <reference types="vite/client" />

/** This is a build for tests; see `worker/where.ts`. */
declare const APART: boolean;

/** The mark of the build this script belongs to; see `between/build.ts`. */
declare const BUILD: string;

/** What is used of the Navigation API. TypeScript's library does not have it yet. */
interface NavigateEvent extends Event { readonly destination: { readonly url: string } }
interface Navigation extends EventTarget {
    addEventListener(type: "navigate", listener: (event: NavigateEvent) => void): void;
    addEventListener(type: "currententrychange", listener: () => void): void;
}
declare const navigation: Navigation;
