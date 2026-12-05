// Properties and actions for the /bombadil fixtures page.
// Run: bombadil/run.sh healthy   (see bombadil/README.md)
import { always, eventually, now } from "@antithesishq/bombadil";
import {
  actions,
  extract,
  registerCustomAction,
  weighted,
} from "@antithesishq/bombadil/browser";
import {
  clicks,
  inputs,
  scroll,
} from "@antithesishq/bombadil/browser/defaults/actions";
import { noResourceLeak } from "@antithesishq/bombadil/browser/extras/resources";

// Defaults kept as-is, except `noUncaughtExceptions`/`noConsoleErrors`, which
// are re-implemented below to ignore only Reflex's known SSR hydration noise.
export {
  noHttpErrorCodes,
  noUnhandledPromiseRejections,
} from "@antithesishq/bombadil/browser/defaults/properties";

// Known framework noise: Reflex's SSR output triggers these React messages on
// every page. Anything else still fails the property.
const KNOWN_NOISE = [
  /Hydration failed because the server rendered/i,
  /There was an error while hydrating/i,
  // Production (minified) builds: 418/423/425 are the hydration mismatches.
  /Minified React error #(418|423|425)\b/,
  /Encountered a script tag while rendering React component/i,
];
const isNoise = (message: string) => KNOWN_NOISE.some((re) => re.test(message));

const MAX_COUNTER = 3; // web/pages/bombadil/page.py
const MAX_NOTIFICATIONS = 5;

// --- Extractors -------------------------------------------------------------

const text = (q: string) =>
  extract((s) => s.document.querySelector(q)?.textContent?.trim() ?? "");

const counter = extract((s) =>
  Number(s.document.querySelector("#counter-value")?.textContent ?? "0"),
);
const notificationCount = extract(
  (s) => s.document.querySelectorAll("[data-notification]").length,
);
const nameError = text("#name-error");
const nameInput = extract(
  (s) => s.document.querySelector<HTMLInputElement>("#name-input")?.value.trim() ?? "",
);
const submitted = text("#submitted-name");
const loading = extract((s) => s.document.querySelector("#loading") !== null);
const loaded = extract((s) => s.document.querySelector("#loaded") !== null);

// Unexpected (non-noise) uncaught exceptions / console errors seen so far.
const unexpectedExceptions = extract((s) =>
  s.errors.uncaughtExceptions
    .map((e) => `${e.text} ${e.remote_object?.description ?? ""}`)
    .filter((m) => !isNoise(m)),
);
const unexpectedConsoleErrors = extract((s) =>
  s.console
    .filter((c) => c.level === "error")
    .map((c) => c.args.map((a) => (typeof a === "string" ? a : JSON.stringify(a))).join(" "))
    .filter((m) => !isNoise(m)),
);

// --- Properties -------------------------------------------------------------

export const noUncaughtExceptions = always(
  () => unexpectedExceptions.current.length === 0,
);
export const noConsoleErrors = always(
  () => unexpectedConsoleErrors.current.length === 0,
);

// Invariant: counter stays within 0..MAX_COUNTER.
export const counterInRange = always(
  () => counter.current >= 0 && counter.current <= MAX_COUNTER,
);

// Invariant: at most MAX_NOTIFICATIONS visible.
export const maxNotifications = always(
  () => notificationCount.current <= MAX_NOTIFICATIONS,
);

// Guarantee: once the submitted name is the one in the input (the latest
// submit was valid), any validation error goes away. Eventual, because the
// UI updates over a websocket round trip.
export const errorClearsOnSuccess = always(
  now(
    () => submitted.current !== "" && submitted.current === nameInput.current,
  ).implies(eventually(() => nameError.current === "").within(5, "seconds")),
);

// Liveness: loading ends, and data then appears. Generous window: Bombadil
// floods the websocket and Reflex handles one client's events serially.
export const loadingEnds = always(
  now(() => loading.current).implies(
    eventually(() => !loading.current).within(10, "seconds"),
  ),
);
export const dataAppearsAfterLoading = always(
  now(() => loading.current).implies(
    eventually(() => loaded.current).within(10, "seconds"),
  ),
);

// Resource leaks: DOM growth per window stays bounded (`?bug=leak` breaks it).
export const noDomLeak = noResourceLeak({
  metric: "dom_nodes",
  growthLimit: 600,
  windowMillis: 10_000,
});

// --- Custom actions ---------------------------------------------------------

// React-controlled inputs ignore plain `.value =`; use the native setter.
const fillName = registerCustomAction(
  "fillName",
  async (document, _window, value: string) => {
    const input = document.querySelector<HTMLInputElement>("#name-input");
    if (!input) throw new Error("name input not found");
    input.focus();
    const set = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )?.set;
    set?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  },
);

// Multi-step shortcut: reach deep states (cap checks) in one action.
const notifyBurst = registerCustomAction(
  "notifyBurst",
  async (document, _window, times: number) => {
    const button = document.querySelector<HTMLButtonElement>(
      "[data-testid=notify]",
    );
    if (!button) throw new Error("notify button not found");
    for (let i = 0; i < times; i++) button.click();
  },
);

const fixtureActions = actions(() => [
  fillName("Ada"),
  fillName("  "),
  fillName(""),
  notifyBurst(MAX_NOTIFICATIONS + 2),
]);

// --- Action weights ---------------------------------------------------------

// Bias exploration towards the fixtures; keep a little scrolling for coverage.
// Only the weighted combination is exported (exporting `clicks` too would
// add it again at default weight). Navigation actions stay out: single page.
export const explore = weighted([
  [100, clicks],
  [30, inputs],
  [20, fixtureActions],
  [10, scroll],
]);
