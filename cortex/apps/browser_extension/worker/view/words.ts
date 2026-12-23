/**
 * The few sentences the browser says on its own, because Cortex does not know
 * about them: "Stay on this" belongs to the browser. They follow
 * `cortex/services/presentation/words.py`.
 */

const NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];

/** "Eleven sites wait until 16:20.", or "until you let go" if `until` is empty. Null: nobody has asked for it yet. */
export function waiting(sites: number, until: string | null): string {
    const count = NUMBERS[sites] ?? String(sites);
    const they = `${count.charAt(0).toUpperCase()}${count.slice(1)} ${sites < 2 ? "site waits" : "sites wait"}`;
    return until === null ? `${they}.` : `${they} until ${until || "you let go"}.`;
}

/** "16:20", or "4:20 pm". */
export function clock(at: number, hours24: boolean): string {
    const time = new Date(at);
    const hours = time.getHours(), minutes = String(time.getMinutes()).padStart(2, "0");
    return hours24 ? `${hours}:${minutes}` : `${hours % 12 || 12}:${minutes} ${hours < 12 ? "am" : "pm"}`;
}
