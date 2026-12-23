import { Phrases } from "@shared/ui/phrases";
import type { DayView } from "../../between/snapshot";

const LONGEST = 200;

interface Props {
    day: DayView;
    writing: boolean;
    onWriting: (writing: boolean) => void;
    /** An empty goal is none. */
    onGoal: (title: string) => void;
}

/** The first line. It is the goal, or stands where the goal would be, so this is where one writes it. */
export function Goal({ day, writing, onWriting, onGoal }: Props) {
    const now = day.title_is_goal ? day.title : "";
    if (!writing) {
        return (
            <h1 class="title">
                <button type="button" class="goal" title={now ? `Change the goal: ${now}` : "Set a goal"} onClick={() => { onWriting(true); }}>
                    <Phrases text={day.title} />
                </button>
            </h1>
        );
    }
    const say = (title: string) => {
        onWriting(false);
        if (title.trim() !== now) onGoal(title.trim());
    };
    const others = (day.recent_goals ?? []).filter((goal) => goal !== now).slice(0, 3);
    return (
        <form
            onSubmit={(event) => {
                event.preventDefault();
                say(String(new FormData(event.currentTarget).get("goal") ?? ""));
            }}
            onKeyDown={(event) => {
                if (event.key !== "Escape") return;
                event.preventDefault();
                onWriting(false);
            }}
        >
            <h1 class="unseen">What are you working on?</h1>
            <input
                class="title" name="goal" type="text" ref={begin} defaultValue={now} maxLength={LONGEST}
                placeholder="What are you working on?" aria-label="What are you working on?" autocomplete="off" spellcheck={false}
            />
            {others.length > 0 && (
                <ul class="rows" aria-label="Goals you had before">
                    {others.map((goal) => (
                        <li key={goal}><button type="button" class="line" title={goal} onClick={() => { say(goal); }}><strong>{goal}</strong></button></li>
                    ))}
                </ul>
            )}
            <div class="bar foot">
                <button type="submit" class="press main">Set the goal</button>
                {now && <button type="button" class="press" onClick={() => { say(""); }}>No goal</button>}
                <button type="button" class="press far" onClick={() => { onWriting(false); }}>Never mind</button>
            </div>
        </form>
    );
}

/** What is typed replaces the old goal. */
function begin(field: HTMLInputElement | null): void {
    field?.select();
}
