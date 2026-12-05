// Default properties and actions for the real index page (`/`).
// Run: bombadil/run.sh index   (see bombadil/README.md)
import { weighted } from "@antithesishq/bombadil/browser";
import {
  clicks,
  inputs,
  scroll,
} from "@antithesishq/bombadil/browser/defaults/actions";

// Same defaults as specification.ts (console errors/hydration warnings are
// framework noise under Reflex SSR).
export {
  noHttpErrorCodes,
  noUnhandledPromiseRejections,
} from "@antithesishq/bombadil/browser/defaults/properties";

// No fixture-specific actions: the index page has no stable fixture hooks, so
// explore it with the default clicks/inputs/scroll (tabs, theme toggle, demo).
export const explore = weighted([
  [100, clicks],
  [30, inputs],
  [10, scroll],
]);
