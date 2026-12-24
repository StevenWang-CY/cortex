/** "16:20", or "4:20 pm". */
export function clock(at: number, hours24: boolean): string {
    const time = new Date(at);
    const hours = time.getHours(), minutes = String(time.getMinutes()).padStart(2, "0");
    return hours24 ? `${hours}:${minutes}` : `${hours % 12 || 12}:${minutes} ${hours < 12 ? "am" : "pm"}`;
}
