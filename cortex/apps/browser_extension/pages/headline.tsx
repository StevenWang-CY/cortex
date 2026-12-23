import { Phrases } from "@shared/ui/phrases";

/** Above this width, in letters, a goal is a paragraph and not a headline. */
const LONG = 44;
/** Letters that are as wide as two of ours. */
const WIDE = /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60]/u;

/** The first line of a page, in the largest type there is. If there is no room for all of it, the pointer shows the rest. */
export function Headline({ text }: { text: string }) {
    const long = [...text].reduce((width, letter) => width + (WIDE.test(letter) ? 2 : 1), 0) > LONG;
    return <h1 class={long ? "headline long" : "headline"} title={long ? text : undefined}><Phrases text={text} /></h1>;
}
