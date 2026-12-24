/**
 * Joins the owners to Chrome and to each other. Nothing is decided here.
 *
 *     connection    the one line to Cortex
 *     participant   the only one who changes tabs because Cortex says so
 *     presses       what somebody pressed, on its way to Cortex
 *     focus         "Stay on this"
 *     readings      how far the person is on the learning sites
 *     workspace     what is open here and could be carried on with elsewhere
 *     whereabouts   which page is in front
 *     lifecycle     starts and stops Cortex
 *     view          what the pages draw
 *     pages         which of them somebody can see
 *
 * Chrome ends this worker whenever nothing happens and starts it again for the
 * next event, which it only delivers to listeners that are there from the first
 * moment. So every listener is registered here, at the top level, and every
 * owner reads what it kept before it answers.
 */
import type { Forgotten } from "@shared/generated/cortex_schemas";
import type { Frame, Said } from "@shared/wire/envelope";
import { daysIn, type Span } from "@shared/wire/forget";
import { isPaused } from "@shared/wire/front";
import { Seen } from "@shared/wire/seen";
import { RENEWED } from "./between/build";
import { NEW_TAB } from "./between/snapshot";
import { context } from "./worker/activity/context";
import { asContext, asReading, readProblem } from "./worker/activity/problem";
import { Readings } from "./worker/activity/readings";
import { Whereabouts } from "./worker/activity/whereabouts";
import { Workspace } from "./worker/activity/workspace";
import { Connection } from "./worker/connection/connection";
import { Key } from "./worker/connection/key";
import { SELF, self } from "./worker/connection/self";
import * as disk from "./worker/disk";
import { Focus, leave, OVER } from "./worker/focus/focus";
import { Lifecycle } from "./worker/lifecycle/lifecycle";
import { ask } from "./worker/native";
import { ALLOWED } from "./worker/participant/allowed";
import { BrowserParticipant } from "./worker/participant/participant";
import { JOURNAL } from "./worker/participant/store";
import { Presses } from "./worker/presses";
import { type Frames, hear } from "./worker/routes/frames";
import { route, type Tables } from "./worker/routes/messages";
import { TIDIED, tidyUp } from "./worker/tidy-up";
import { lookForUpdate } from "./worker/update";
import { Pages } from "./worker/view/pages";
import { View } from "./worker/view/view";
import { SOCKET } from "./worker/where";

const REACH = "reach";
/** Often enough to be there soon after Cortex was started by hand. Chrome allows no less. */
const REACH_MINUTES = 0.5;
/** Somebody has pressed something, and this worker may have just woken up. */
const PRESS_MS = 3_000;
/**
 * What stays when the person wants everything erased, because it is not about them: which
 * browser this is, what Cortex may do in it, which of its commands are over, whether it has
 * the new tab, and what was done after an update.
 */
const STAYS = [SELF, ALLOWED, JOURNAL, NEW_TAB, TIDIED, RENEWED];

// -- the owners -----------------------------------------------------------------------

const now = () => Date.now();
const key = new Key(ask);

const connection = new Connection({
    url: SOCKET,
    key,
    self,
    turned: stand,
    met: (epoch) => {
        void view.met();
        seen.met();
        lifecycle.met();
        void participant.connected(epoch);
        void readings.met();
        // With an update of the app, another Cortex and another extension come at the same time.
        update();
    },
    heard: (frame) => { hear(frames, frame); },
});

const participant = new BrowserParticipant({
    say: (type, payload) => connection.say(type, payload),
    instance: async () => (await self()).client_instance_id,
    opening: (tab) => { focus.expects(tab); },
});

const lifecycle = new Lifecycle({
    connection,
    ask,
    key: () => key.get(),
    changed: stand,
    now: () => performance.now(),
    pause,
    fetch: (...request) => fetch(...request),
});

const presses = new Presses({
    say: async (type, payload) => await connection.ready(PRESS_MS) && connection.say(type, payload),
    instance: async () => (await self()).client_instance_id,
    now,
});

const focus = new Focus({
    changed: (stance) => {
        void view.stays(stance);
        // What they say of a site goes for the page in front as well.
        void whereabouts.look();
    },
    free: async (address) => await view.held() || view.offers(address),
    now,
});

const readings = new Readings({ say: (activities) => connection.say("ACTIVITY_SYNC", { activities }), now });
const workspace = new Workspace(readings);
const whereabouts = new Whereabouts((front) => connection.say("IN_FRONT", front), (address) => focus.draws(address));
const seen = new Seen((on) => connection.say("PAGE_WATCH", { page: "today", on }));
const pages = new Pages((on) => { seen.is(on); });
const view: View = new View({ before: () => focus.now(), took: (day) => { measures(!isPaused(day)); } });

// -- what Cortex says --------------------------------------------------------------------

const frames: Frames = {
    SETTINGS_SYNC: ({ payload }) => {
        void participant.settings(payload);
        if (typeof payload.new_tab_page === "boolean") void view.newTab(payload.new_tab_page);
    },
    DAY_VIEW: ({ payload }) => view.today(payload),
    SUGGESTION_VIEW: ({ payload }) => view.suggests(payload),
    INTERVENTION_APPLY: ({ payload }) => participant.do(payload),
    INTERVENTION_RESTORE: ({ payload }) => participant.undo(payload),
    INTERVENTION_TRANSACTION_STATE: ({ payload }) => participant.state(payload),
    INTERVENTION_RECEIPT_REJECTED: ({ payload }) => participant.rejected(payload),
    CONTEXT_REQUEST: (question) => answer(question, "CONTEXT_RESPONSE", async () => ({ browser_context: await context(now(), (address) => focus.draws(address)) })),
    WORKSPACE_REPORT: (question) => answer(question, "WORKSPACE_REPORT", () => workspace.report()),
    FORGET_EVERYTHING: (question) => answer(question, "FORGET_EVERYTHING", () => forget(null)),
    FORGET_DAYS: (question) => answer(question, "FORGET_DAYS", async () => forget(daysIn(question.payload))),
};

/**
 * Everything about the person, or what is from some days. First nobody knows it any more, so that nobody writes it
 * down again. Whatever Cortex has said of the day goes in any case: there may be a goal in it from any of them.
 */
async function forget(days: readonly Span[] | null): Promise<Forgotten> {
    // Cortex has forgotten it as well. With the next day it hears anew what is in front, and pages begin new visits.
    measures(false);
    await Promise.all([participant, focus, readings, view].map((owner) => owner.forget(days)));
    await (days === null ? disk.erase(STAYS) : disk.anew());
    // It hears once more who we are, and says everything once more, as if it was only met now.
    void view.met();
    connection.again();
    return { forgotten: true };
}

/** Cortex waits for an answer, so there is one also if nothing could be found out. */
async function answer({ correlation: question }: Frame, type: Said, find: () => Promise<object>): Promise<void> {
    connection.say(type, await find().catch(() => ({})), question);
}

// -- what the person presses, and what the sites report -----------------------------------

const tables: Tables = {
    presses: {
        suggestion: ({ act }) => presses.suggestion(act),
        pause: ({ act }) => presses.pause(act),
        "pick up": ({ act }) => presses.pickUp(act),
        goal: ({ title }) => presses.goal(title),
        stay: ({ minutes }) => (minutes === null ? focus.letGo() : focus.stay(minutes)),
        anyway: ({ url }) => focus.anyway(url),
        site: ({ name, waits }) => focus.waits(name, waits),
        "another site": ({ address }) => focus.another(address),
        back: (_, { tab }) => (tab?.id === undefined ? false : leave(tab.id)),
        start: () => lifecycle.start(),
        stop: () => {
            // Whoever quits Cortex does not want anything of it to go on.
            void focus.letGo();
            return lifecycle.stop();
        },
        open: () => lifecycle.open(),
        look: ({ build }) => {
            if (build !== BUILD) update();
            reach(true);
        },
    },
    reports: {
        reading: ({ reading }, { tab, origin }) => (tab && !tab.incognito ? readings.take(reading, origin) : false),
        problem: async ({ problem: said, seconds, since }, { tab, origin }) => {
            const problem = tab && !tab.incognito && readings.counts(since) ? readProblem(said) : null;
            if (!problem) return false;
            connection.say("LEETCODE_CONTEXT_UPDATE", asContext(problem));
            return readings.take(asReading(problem, origin, seconds, since), origin);
        },
    },
};

// -- Chrome's events ------------------------------------------------------------------------

chrome.runtime.onMessage.addListener((message: unknown, sender, respond) => {
    route(tables, message, sender).then(respond, (error: unknown) => {
        console.warn("[cortex] something asked for was not done:", String(error));
        respond(false);
    });
    return true;
});

chrome.runtime.onConnect.addListener((line) => { pages.comes(line); });

chrome.webNavigation.onCommitted.addListener(({ tabId: tab, frameId: frame, url: address, transitionType: type, transitionQualifiers: how }) => {
    if (frame !== 0) return;
    // Chrome calls it a reload as well when it brings back a closed tab, copies one, or starts with the pages of the last time.
    const returning = type === "reload" || how.includes("forward_back");
    const sent = how.includes("client_redirect") && !returning;
    void focus.arrives({ tab, address, returning, sent });
    void participant.moves({ tab, address, what: sent ? "sent on" : "another page" });
});
chrome.webNavigation.onHistoryStateUpdated.addListener(({ tabId: tab, frameId: frame, url: address }) => {
    if (frame === 0) void participant.moves({ tab, address, what: "renamed" });
});
chrome.webNavigation.onCompleted.addListener(({ tabId: tab, frameId: frame, url: address }) => {
    if (frame === 0) void participant.moves({ tab, address, what: "loaded" });
});

chrome.webNavigation.onCreatedNavigationTarget.addListener(({ sourceTabId: from, tabId: tab, url: address }) => { void focus.opens({ from, tab, address }); });

chrome.tabs.onCreated.addListener((tab) => { workspace.opened(tab); });
chrome.tabs.onActivated.addListener(({ tabId: tab }) => {
    whereabouts.comes(tab);
    workspace.visited(tab);
    void participant.moves({ tab, what: "visited" });
});
chrome.tabs.onUpdated.addListener((tab, change, { active }) => { if (active) whereabouts.changes(tab, change); });
chrome.windows.onFocusChanged.addListener(() => { void whereabouts.look(); });

chrome.alarms.onAlarm.addListener(({ name }) => {
    if (name === OVER) void focus.look();
    if (name === REACH) reach();
});

chrome.commands.onCommand.addListener((command) => {
    if (command === "pause-cortex") void view.held().then((held) => presses.pause({ kind: held ? "resume" : "pause" }));
    if (command === "open-cortex") void lifecycle.open();
});

// Without this Chrome would not start the worker before somebody needs it.
chrome.runtime.onStartup.addListener(() => {
    void focus.restarted();
    void readings.lapse();
});

chrome.runtime.onInstalled.addListener(({ reason }) => {
    if (reason === "install") void chrome.tabs.create({ url: chrome.runtime.getURL("setup.html") });
});

// The scripts on the learning sites share a process with those sites. What is kept here is not for them.
void chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
update();
attempt("what earlier versions kept is still there", tidyUp());
// Chrome may lose an alarm when it is closed.
attempt("nobody will look for Cortex later", chrome.alarms.create(REACH, { periodInMinutes: REACH_MINUTES }));
void focus.look();
reach();

// -- small things ------------------------------------------------------------------------------

/** Look whether Cortex is there, unless somebody is starting or stopping it. */
function reach(somebody = false): void {
    if (lifecycle.phase === "idle") connection.open(somebody);
}

/** Whether Cortex wants to hear what the person has in front, and how far they are on it: while it is there, and not paused. */
function measures(yes: boolean): void {
    whereabouts.wants(yes);
    readings.wants(yes);
}

/** Where Cortex stands, for the pages. If nobody is there: could this browser start it at all? */
function stand(): void {
    if (connection.state !== "open") measures(false);
    const tell = (linked: boolean): void => {
        void view.stands({ connection: connection.state, phase: lifecycle.phase, trouble: lifecycle.trouble, linked });
    };
    if (connection.state === "closed") key.known(tell);
    else tell(true);
}

function update(): void {
    attempt("whether there is an update is not known", lookForUpdate(() => focus.makeWay()));
}

/** If this fails, somebody will try again later. `otherwise` is for the log. */
function attempt(otherwise: string, work: Promise<void>): void {
    work.catch((error: unknown) => { console.warn(`[cortex] ${otherwise}:`, String(error)); });
}

/** Wait. The call to the browser keeps this worker alive while it does. */
async function pause(milliseconds: number): Promise<void> {
    void chrome.runtime.getPlatformInfo();
    await new Promise((resolve) => { setTimeout(resolve, milliseconds); });
}
