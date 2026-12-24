/** "16:20", or "4:20 pm". Of twelve in the day and at night nobody is sure which is am and which is pm, so these two have their names. As in `services/presentation/words.py`. */
export function clock(at: number, hours24: boolean): string {
    const time = new Date(at);
    const hours = time.getHours(), minutes = String(time.getMinutes()).padStart(2, "0");
    if (hours24) return `${hours}:${minutes}`;
    if (hours % 12 === 0 && minutes === "00") return hours ? "noon" : "midnight";
    return `${hours % 12 || 12}:${minutes} ${hours < 12 ? "am" : "pm"}`;
}
