/**
 * What may be written down or passed on about a page.
 *
 * Titles come from web pages, so they are cut to size and rid of secrets, of
 * folders on this Mac, and of characters that only serve to deceive. Addresses
 * lose names, passwords, and every parameter that is not known to say which page
 * it is.
 */
import { onTheWeb, parse } from "../address";

const LONGEST_TITLE = 160;
const LONGEST_ADDRESS = 2_048;

/** Text direction overrides and characters without width. */
const HIDDEN = /[\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]/gu;
const CONTROL = /[\u0000-\u001f\u007f-\u009f]+/gu;

/** What gives something away as a secret, and what stays in its place. */
const SECRETS: readonly (readonly [RegExp, string])[] = [
    [/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*/gsu, "…"],
    // Keys and tokens of well-known makes, wherever they turn up.
    [/\b(?:(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|sk-[\w-]{16,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,})/gu, "…"],
    // The name and the password before a host.
    [/\b([a-z][a-z0-9+.-]*:\/\/)[^\s/@]+@/giu, "$1"],
    // Something that is called a secret. After a colon or a space it also has to look like one,
    // or a page about passwords could not say what it is about.
    [/\b((?:api|access|auth|client|secret|private)[_ -]?(?:key|token|secret)|authorization|bearer|passwo?r?d|passphrase|pwd|secret|token)(\s*=\s*["']?)[^\s"',;]{4,}/giu, "$1$2…"],
    [/\b((?:api|access|auth|client|secret|private)[_ -]?(?:key|token|secret)|authorization|bearer|passwo?r?d|passphrase|pwd|secret|token)(\s*:\s*["']?|\s+)(?=[^\s"',;]*\d)[^\s"',;]{8,}/giu, "$1$2…"],
    // Folders on this Mac, or on another machine. The file itself keeps its name.
    [/(^|[\s('"=:])(?:\/(?:Users|home|Volumes|private|opt|var|tmp)\/|~\/|[a-z]:\\|\\\\)(?:[^\s'"<>|/\\]+[/\\])*/giu, "$1…/"],
];

export function cleanTitle(title: unknown, longest = LONGEST_TITLE): string {
    if (typeof title !== "string") return "";
    const plain = title.slice(0, 4_096).normalize("NFC").replace(HIDDEN, "").replace(CONTROL, " ");
    return withoutSecrets(plain).replace(/\s+/gu, " ").trim().slice(0, longest);
}

/** Letters in another dress are read as what they are, but only a title with a secret in it is written anew. */
function withoutSecrets(text: string): string {
    const read = text.normalize("NFKC");
    const clean = SECRETS.reduce((left, [secret, instead]) => left.replace(secret, instead), read);
    return clean === read ? text : clean;
}

/**
 * The title of the page in a tab. A page without one is shown under its whole
 * address, which may hold a key, so to us it has none.
 */
export function titleOf({ title = "", url }: { readonly title?: string; readonly url?: string }): string {
    const { host = "", pathname = "", search = "" } = parse(url) ?? {};
    const shown = decoded(title), path = decoded(pathname + search);
    const isAddress = /^[\w-]+:\/\//.test(shown) || (host !== "" && (shown === host || shown.startsWith(`${host}/`)))
        || (path.length > 1 && shown.endsWith(path));
    return isAddress ? "" : cleanTitle(title);
}

export function decoded(text: string): string {
    try {
        return decodeURIComponent(text);
    } catch {
        return text;
    }
}

/** Parameters with which sites say which page, video or thread it is. All others may be anything, keys included. */
const NAMES_A_PAGE = new Set(["v", "list", "p", "id", "page", "title", "t", "f", "item", "article", "abstract_id"]);
/** The part after the # can be a key as well. These say where in a document one is. */
const NAMES_A_PLACE = /^#(?:slide=id\.[\w.-]+|scrollTo=[\w-]+|page=\d+)$/;

/** The address of a page with nothing in it that is not needed to open it. Null if it cannot be opened from anywhere. */
export function cleanAddress(address: string | undefined): string | null {
    const url = onTheWeb(address);
    if (!url) return null;
    url.username = url.password = "";
    if (!NAMES_A_PLACE.test(url.hash)) url.hash = "";
    for (const [name, value] of [...url.searchParams]) {
        if (!NAMES_A_PAGE.has(name) || value.length > 100 || withoutSecrets(value) !== value) url.searchParams.delete(name);
    }
    return url.href.length <= LONGEST_ADDRESS ? url.href : null;
}

/** On this Mac, in this house or in this company: nobody can open it elsewhere. */
const ONLY_HERE = [
    /^[^.]+$|\.(?:local|lan|home|internal|intranet|corp|private|arpa)$|^\[/,
    /^(?:0|10|127)\.|^192\.168\.|^169\.254\.|^172\.(?:1[6-9]|2\d|3[01])\.|^100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./,
];
/** Letters, money, health, passwords, the state. */
const PERSONAL_HOSTS = [
    /(?:^|\.)(?:mail|webmail|accounts?|myaccount|login|signin|auth|sso|id|bank|banking|ebanking|pay|payments?|wallet|hooks|mychart|patients?|health)\./,
    /(?:^|\.)(?:gmail|outlook|live|proton|protonmail|fastmail|icloud)\.(?:com|me)$/,
    /(?:^|\.)(?:chase|bankofamerica|wellsfargo|citi|citibank|capitalone|hsbc|barclays|santander|ing|revolut|paypal|venmo|wise|coinbase|kraken|binance|alipay)\.[a-z]{2,3}(?:\.[a-z]{2})?$/,
    /(?:^|\.)cash\.app$|(?:^|\.)n26\.com$/,
    /(?:^|\.)(?:1password|bitwarden|lastpass|dashlane|nordpass)\.(?:com|eu)$/,
    /(?:^|\.)(?:kp|cigna|aetna|bcbs|doctolib)\.(?:com|org|de|fr)$/,
    /(?:^|\.)gov(?:\.[a-z]{2})?$/,
];
/** What a part of the path is called where somebody proves who they are, or pays. `reset-password` and `magic-link` as well, but not `how-to-login-users`. */
const PRIVATE = "(?:log|sign)[-_]?(?:in|on|up|out)|auth|oauth2?|sso|saml|passwords?|reset|verify|verification|confirm|confirmation|invite|invitation|unsubscribe|magic|recovery?|activate|activation|accounts?|checkout|payments?|billing";
const BESIDE = "forgot|change|new|my|user|email|link|code|request|set";
const PRIVATE_PATHS = new RegExp(`/(?:(?:${BESIDE})[-_])*(?:${PRIVATE})(?:[-_](?:${PRIVATE}|${BESIDE}))*(?:[/.?]|$)`, "i");
const SEARCHES = /^(?:www\.)?(?:google\.[a-z.]+|bing\.com|duckduckgo\.com)$/;

/** Letters, money, health, passwords. Of such a page nobody hears more than that there is one, and that goes for Cortex as well. */
export function isPersonal(address: string | undefined): boolean {
    const url = onTheWeb(address);
    return url !== null && (PERSONAL_HOSTS.some((host) => host.test(url.hostname)) || PRIVATE_PATHS.test(url.pathname));
}

/** Pages that are never passed on, not even to a person's own other Mac. */
export function isPrivate(address: string | undefined): boolean {
    const url = onTheWeb(address);
    if (!url || isPersonal(address)) return true;
    return ONLY_HERE.some((host) => host.test(url.hostname)) || SEARCHES.test(url.hostname);
}
