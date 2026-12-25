import { useEffect } from "preact/hooks";
import { say } from "./said";

/** What is said about a press that nobody has answered: what is still so. Those who listen hear it as well. */
export function Trouble({ words }: { words: string }) {
    useEffect(() => { say(words); }, [words]);
    return words ? <p class="under trouble">{words}</p> : null;
}
