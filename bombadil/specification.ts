// Properties and actions for the /bombadil fixtures page.
// Run: npm run bombadil   (app must be serving on http://localhost:3000)
import { always, eventually, now } from "@antithesishq/bombadil";
import { extract } from "@antithesishq/bombadil/browser";

const counter = extract(
  (state) =>
    Number(state.document.querySelector("#counter-value")?.textContent ?? "0"),
);
const notificationCount = extract(
  (state) => state.document.querySelectorAll("[data-notification]").length,
);
const nameError = extract(
  (state) => state.document.querySelector("#name-error")?.textContent?.trim() ?? "",
);
const submitted = extract(
  (state) =>
    state.document.querySelector("#submitted-name")?.textContent?.trim() ?? "",
);
const loading = extract(
  (state) => state.document.querySelector("#loading") !== null,
);

// Counter stays within 0..3 (MAX_COUNTER in web/pages/bombadil/page.py).
export const counterInRange = always(
  () => counter.current >= 0 && counter.current <= 3,
);

// At most 5 notifications are ever visible.
export const maxNotifications = always(() => notificationCount.current <= 5);

// Once a name is submitted successfully, the validation error is gone.
export const errorClearsOnSuccess = always(
  now(() => submitted.current !== "").implies(
    now(() => nameError.current === ""),
  ),
);

// Loading never lasts forever (generous window: Bombadil floods the websocket
// with clicks, and Reflex handles each client's events one at a time).
export const loadingEnds = always(
  now(() => loading.current).implies(
    eventually(() => !loading.current).within(10, "seconds"),
  ),
);

// Default action generators (clicks, typing, scrolling, navigation). Without
// this re-export a custom spec has no actions at all.
// back/forward/reload/navigation are omitted: this is a single page, and they
// would only reset the fixtures' state and make deep states harder to reach.
export {
  clicks,
  inputs,
  scroll,
  waitOnce,
} from "@antithesishq/bombadil/browser/defaults/actions";

// Default properties, selectively. `noUncaughtExceptions` and `noConsoleErrors`
// are left out: Reflex's SSR emits a React hydration warning on every page
// (framework noise, not an app bug). Re-add them once that is fixed upstream.
export {
  noHttpErrorCodes,
  noUnhandledPromiseRejections,
} from "@antithesishq/bombadil/browser/defaults/properties";
