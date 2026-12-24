/** What the worker complains about in its console. Both run there, so they may use nothing from outside. */
interface Here { complaints?: string[] }

export function noteComplaints(): void {
    const complaints: string[] = (globalThis as Here).complaints = [];
    for (const kind of ["warn", "error"] as const) {
        const say = console[kind].bind(console);
        console[kind] = (...said: unknown[]) => {
            complaints.push(`worker: ${said.map(String).join(" ")}`);
            say(...said);
        };
    }
    globalThis.addEventListener("unhandledrejection", ({ reason }) => { complaints.push(`worker: ${String(reason)}`); });
}

/** Nothing, if the browser has put that worker to sleep since. */
export function readComplaints(): readonly string[] {
    return (globalThis as Here).complaints ?? [];
}
