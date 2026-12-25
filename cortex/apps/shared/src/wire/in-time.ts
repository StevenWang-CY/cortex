/** It was waited for long enough. It may still happen. */
export class Late extends Error {
    override name = "Late";
}

/** Wait for this, but no longer than so many milliseconds. Then it throws, and the work goes on without anybody. */
export async function inTime<Answer>(work: Promise<Answer>, within: number): Promise<Answer> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<never>((_, reject) => {
        timer = setTimeout(() => { reject(new Late(`no answer within ${within} ms`)); }, within);
    });
    try {
        return await Promise.race([work, late]);
    } finally {
        clearTimeout(timer);
    }
}
