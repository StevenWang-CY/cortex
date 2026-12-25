/** Two lines, and somebody changing from one to the other. */
export function Mark({ held = false }: { held?: boolean }) {
    return (
        <svg viewBox="0 0 20 16" aria-hidden="true" fill="none" stroke="currentColor">
            <path d="M1 3.5h18M1 12.5h18" opacity={held ? 1 : 0.45} stroke-width={held ? 1.8 : 1} />
            {held ? (
                <path d="M7.5 3.5v9M12.5 3.5v9" stroke-width="2.4" />
            ) : (
                <path d="M1 3.5h5.5l7 9H19" stroke-width="2.6" stroke-linejoin="round" />
            )}
        </svg>
    );
}

export function Brand({ held = false }: { held?: boolean }) {
    return (
        <span class="brand">
            <Mark held={held} />
            Cortex
        </span>
    );
}
