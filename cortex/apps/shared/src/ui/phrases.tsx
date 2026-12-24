/** Text whose lines end between words, in languages that are written without spaces too. */

import type { JSX } from "preact";

/** Scripts that put no space between words. */
const WITHOUT_SPACES = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Thai}\p{Script=Khmer}\p{Script=Lao}]/u;

/**
 * A browser may break a Chinese line after any character, and a large title then
 * ends in the middle of a word. `word-break: keep-all` forbids that, and here are
 * the places where it is allowed: before a word, unless something opens before it.
 * Between two pieces of Latin the browser knows better: it takes the name of a file
 * for several words, and `parser.py` is one.
 */
export function Phrases({ text }: { text: string }): JSX.Element {
    if (!WITHOUT_SPACES.test(text)) return <>{text}</>;
    const parts = [...new Intl.Segmenter(undefined, { granularity: "word" }).segment(text)];
    return (
        <>
            {parts.map(({ segment, isWordLike }, index) => {
                const before = parts[index - 1];
                const mayBreak = isWordLike && before !== undefined && WITHOUT_SPACES.test(before.segment + segment) && !/[\p{Ps}\p{Pi}]$/u.test(before.segment);
                return mayBreak ? [<wbr key={index} />, segment] : segment;
            })}
        </>
    );
}
