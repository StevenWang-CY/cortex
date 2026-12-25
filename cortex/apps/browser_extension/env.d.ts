/// <reference types="vite/client" />

/** In a build for tests the first of the two ports it speaks to, and otherwise 0; see `worker/where.ts`. */
declare const APART: number;

/** The mark of the build this script belongs to; see `between/build.ts`. */
declare const BUILD: string;

/** What is used of the Navigation API. TypeScript's library does not have it yet. */
interface NavigateEvent extends Event { readonly destination: { readonly url: string } }
interface Navigation extends EventTarget {
    addEventListener(type: "navigate", listener: (event: NavigateEvent) => void): void;
    addEventListener(type: "currententrychange", listener: () => void): void;
}
declare const navigation: Navigation;
