/**
 * Ask once, and remember the answer. A failure is no answer, and above all not
 * the answer that there is nothing: whoever asks next asks anew.
 */
export function once<Answer>(ask: () => Promise<Answer>): () => Promise<Answer> {
    let asked: Promise<Answer> | null = null;
    return () => {
        asked ??= ask().catch((error: unknown) => {
            asked = null;
            throw error;
        });
        return asked;
    };
}
