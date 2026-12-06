// The boundary between aluda's egui app and middleware's browser deploy
// code. It is deliberately the thinnest thing that can be called a
// boundary: it contains **no protocol**. Every byte that goes down the
// wire -- the loader's begin/chunk/commit framing, the 54-byte commit
// message, the signature, the trust-state decision -- comes from
// middleware, because there must be exactly one implementation of the
// deploy sequence and it must be the one an operator runs
// (docs/fleet-rung.md 5.1, the same argument that makes `aluda deploy`
// shell out to `mwctl` rather than linking it).
//
// Why a file in this repository at all, rather than importing middleware
// from the Rust side directly:
//
//   * wasm-bindgen's `module = "..."` import is resolved by the browser
//     at page load, with no bundler in trunk's pipeline, so the module it
//     names must exist and must have no bare specifiers. A file that is
//     always present and loads middleware *lazily* keeps the page
//     working when the bundle is absent, which matters because the
//     bundle is built from the sibling `../middleware` checkout and a
//     plain `trunk build` does not build it.
//   * the two functions the Rust side imports are shaped for the egui
//     frame loop (fire-and-forget plus a callback), not for TypeScript.
//     Adapting that here keeps middleware's API free of aluda's needs.
//
// The bundle is `mw-deploy.js` beside this file: an ES module built from
// middleware's `web/src/deploy/index.ts` by its own vite lib build, so it
// is middleware's tested code and not a copy of it. Expected exports:
//
//   capabilities() -> { webSerial, jspi, secureContext }
//   deploy({ image, binding, onEvent, passphrase, algorithm })
//       -> Promise<{ version, fingerprint, nodeId, bumped, signed, boundDigest }>
//
// where `deploy` prompts for a serial port, loads or creates the
// non-extractable P-256 signing key, reads the device's trust state,
// installs the binding, signs the commit and uploads; `onEvent` receives
// the records this file forwards unchanged. See middleware
// `web/src/deploy/index.ts` for the authoritative types.

const BUNDLE = "./mw-deploy.js";

/** The loaded bundle, or the reason it could not be loaded. */
let bundle = null;
let bundleError = null;

/**
 * Loads middleware's deploy bundle once, lazily.
 *
 * A missing bundle is a normal state, not a crash: the page still runs,
 * the Deploy pane says what is missing, and everything that does not
 * need a device (generating and hashing the payload) keeps working.
 */
async function middleware() {
  if (bundle) return bundle;
  if (bundleError) throw bundleError;
  try {
    bundle = await import(BUNDLE);
    return bundle;
  } catch (e) {
    bundleError = new Error(
      `middleware's deploy bundle (${BUNDLE}) is not beside this page, so ` +
        `signing and uploading are unavailable. Build it from the sibling ` +
        `middleware checkout (npm run build:deploy in its web/) and copy ` +
        `mw-deploy.js next to index.html. Cause: ${e && e.message ? e.message : e}`,
    );
    throw bundleError;
  }
}

/**
 * What this browser can do, as the Rust side's `Capabilities` reads it.
 *
 * **Synchronous, pure, and it never throws** -- the pane calls it every
 * frame, so it may not touch the network, may not import anything, and
 * reports an absent API as `false` rather than as an exception.
 *
 * Whether middleware's bundle is beside the page is deliberately *not*
 * reported here. It is not a property of the browser, it is a property of
 * how the page was built, and conflating the two would show "unsupported
 * browser" for a missing file. A missing bundle surfaces where it
 * matters: as `aludaDeploy`'s terminal `failed` event, with a message
 * saying how to build it.
 *
 * Web Serial and JSPI are Chrome and Edge desktop only; neither Safari
 * nor Firefox nor iOS has either. Web Serial also needs a secure context,
 * so on plain http from anywhere but localhost `navigator.serial` is
 * simply absent, and "not a secure context" is the useful half of that.
 */
export function aludaCapabilities() {
  const nav = typeof navigator === "object" && navigator ? navigator : {};
  const wasm = typeof WebAssembly === "object" && WebAssembly ? WebAssembly : {};
  return {
    webSerial: typeof nav.serial === "object" && nav.serial !== null,
    jspi:
      typeof wasm.Suspending === "function" && typeof wasm.promising === "function",
    secureContext: typeof isSecureContext === "boolean" ? isSecureContext : false,
  };
}

/**
 * Signs `image` with the page's non-extractable P-256 key and uploads it
 * over Web Serial, reporting progress through `onEvent`.
 *
 * `passphrase` is used only when this browser holds no key yet: the key
 * is generated extractable inside middleware's `createSigningKey`, an
 * encrypted backup is made under that passphrase, and what is stored is
 * a non-extractable re-import. An empty passphrase means "do not create
 * one", and middleware refuses rather than storing a key with no backup
 * -- losing it means a trip to the board with BOOT held.
 *
 * `onEvent` is called with plain objects:
 *   { kind: "progress", done, total }
 *   { kind: "note", text }
 *   { kind: "done", version, fingerprint, nodeId }
 *   { kind: "failed", text }
 * Exactly one terminal event ("done" or "failed") is delivered, so the
 * Rust side's poll loop always reaches an end state -- including when
 * the bundle is missing or the user dismisses the port chooser, which are
 * both ordinary outcomes rather than exceptions to propagate.
 */
export async function aludaDeploy(image, binding, onEvent, passphrase) {
  const emit = (event) => {
    try {
      onEvent(event);
    } catch {
      // A throwing callback must not strand the upload; the Rust side
      // has already been handed every earlier event.
    }
  };
  try {
    const mw = await middleware();
    if (typeof mw.deploy !== "function") {
      throw new Error("the deploy bundle exports no deploy()");
    }
    const outcome = await mw.deploy({
      image,
      binding,
      onEvent: emit,
      algorithm: "p256",
      ...(passphrase ? { passphrase } : {}),
    });
    emit({
      kind: "done",
      version: outcome?.version ?? null,
      fingerprint: outcome?.fingerprint ?? null,
      nodeId: outcome?.nodeId ?? null,
    });
    return outcome;
  } catch (e) {
    emit({ kind: "failed", text: e && e.message ? e.message : String(e) });
    return null;
  }
}
