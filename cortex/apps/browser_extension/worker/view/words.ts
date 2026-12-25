/**
 * The few sentences the browser says on its own, because Cortex does not know
 * about them: "Stay on this" belongs to the browser. They follow
 * `cortex/services/presentation/words.py`.
 */

const NUMBERS = (
    "no one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split(" ");

/** "Eleven sites wait until 16:20.", or "until you let them through" if `until` is empty. Null: nobody has asked for it yet, and they will wait once somebody does. */
export function waiting(sites: number, until: string | null): string {
    const count = NUMBERS[sites] ?? String(sites);
    const they = `${count.charAt(0).toUpperCase()}${count.slice(1)} ${sites < 2 ? "site" : "sites"}`;
    if (until === null) return `${they} will wait.`;
    return `${they} ${sites < 2 ? "waits" : "wait"} until ${until || (sites < 2 ? "you let it through" : "you let them through")}.`;
}
