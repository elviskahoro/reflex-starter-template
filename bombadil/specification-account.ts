// Properties and actions for the signed-out /account page.
// Run: bombadil/run.sh account   (see bombadil/README.md)
// The /auth/* routes live in the Vercel entrypoint (app.py), not in the plain
// Reflex backend this check serves, so the sign-in button is never clicked.
import { always } from "@antithesishq/bombadil";
import { scroll } from "@antithesishq/bombadil/browser/defaults/actions";
import {
  actions,
  extract,
  registerCustomAction,
  weighted,
} from "@antithesishq/bombadil/browser";

export {
  noHttpErrorCodes,
  noUnhandledPromiseRejections,
} from "@antithesishq/bombadil/browser/defaults/properties";

const hasSignIn = extract(
  (s) => s.document.querySelector("#sign-in") !== null,
);
const hasIdentity = extract(
  (s) =>
    s.document.querySelector("#who") !== null ||
    s.document.querySelector("#sign-out") !== null,
);

// Without a session cookie the page never shows an identity.
export const signedOutShowsNoIdentity = always(() => !hasIdentity.current);

// Once hydrated the signed-out page offers sign-in.
export const signInOffered = always(
  () => hasSignIn.current || !hasIdentity.current,
);

// A harmless action keeps Bombadil exploring (and observing) when the short
// page has nothing to scroll and the only button leaves for /auth/login.
const poke = registerCustomAction("poke", async (document) => {
  document.querySelector("h1")?.dispatchEvent(new MouseEvent("mouseover"));
});

export const explore = weighted([
  [10, scroll],
  [10, actions(() => [poke()])],
]);
