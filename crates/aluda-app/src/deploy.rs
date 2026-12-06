//! The deploy seam: what this browser can do, what gets signed, and who
//! signs and uploads it.
//!
//! Producing the bytes is pure and runs anywhere
//! ([`aluda_payload_image::patch`] — the same function the native build
//! driver calls, which is what makes an in-page image and a natively
//! built one the same bytes rather than merely similar ones, AL-WEB-01 /
//! AL-WEB-03). *Shipping* them is not: it needs Web Serial to reach the
//! board and WebCrypto to sign the commit, so it exists in Chrome and
//! Edge on the desktop and nowhere else.
//!
//! Everything in that second half sits behind [`DeployBackend`], for the
//! same reason [`crate::sim`] splits a native thread from a frame pump:
//! the egui frame loop must never block, so progress arrives as a polled
//! event stream ([`DeployEvent`]) rather than from an awaited call. The
//! trait also makes the pane testable without a browser — the native
//! backend reports no Web Serial at all (which is how
//! `unsupported_browser_is_reported` runs on a desktop test runner), and
//! [`FakeBackend`] scripts whichever event sequence a test needs.
//!
//! # The template
//!
//! A deployable image is the prebuilt *template* image with its 56-byte
//! parameter block rewritten, so the pane needs the template bytes before
//! it can produce anything. [`TemplateSource`] says where they come from:
//! fetched next to the page on wasm32, `$ALUDA_PAYLOAD_TEMPLATE` on the
//! desktop, supplied directly in tests. Whatever the origin, the bytes are
//! validated with [`aluda_payload_image::locate`] before the pane offers
//! to deploy them, and a template that cannot be located is reported with
//! [`aluda_payload_image::ImageError`]'s own words — those messages are
//! refusals, and paraphrasing a refusal loses the instruction in it.

use aluda_payload_image::{ImageError, image_sha256, patch, standard_binding};
use aluda_robot_core::CtrlParams;
use eframe::egui;

use crate::state::AppState;

/// What this browser can do.
///
/// Web Serial and JSPI are Chrome/Edge desktop only — neither Safari nor
/// Firefox nor any iOS browser has either, and that is a browser decision
/// rather than a missing feature detection, so the pane reports it as an
/// unsupported browser and not as a failure (AL-WEB-07).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Capabilities {
    /// `navigator.serial` exists: the page can open the board's port.
    pub web_serial: bool,
    /// JavaScript Promise Integration exists: the loader protocol's
    /// request/response sequencing can suspend inside wasm.
    pub jspi: bool,
    /// The page is a secure context (https or localhost), without which
    /// `crypto.subtle` — and so commit signing — is unavailable.
    pub secure_context: bool,
}

impl Capabilities {
    /// Nothing available: the desktop build, and every browser that is not
    /// Chrome or Edge on a desktop.
    pub const NONE: Self = Self {
        web_serial: false,
        jspi: false,
        secure_context: false,
    };

    /// Everything available: Chrome or Edge on the desktop, over https.
    pub const ALL: Self = Self {
        web_serial: true,
        jspi: true,
        secure_context: true,
    };

    /// Whether an in-page deploy can be attempted at all.
    #[must_use]
    pub fn can_deploy(self) -> bool {
        self.web_serial && self.jspi && self.secure_context
    }

    /// The missing capabilities, named as the user should read them.
    #[must_use]
    pub fn missing(self) -> Vec<&'static str> {
        let mut missing = Vec::new();
        if !self.web_serial {
            missing.push("Web Serial");
        }
        if !self.jspi {
            missing.push("JSPI");
        }
        if !self.secure_context {
            missing.push("a secure context (https or localhost)");
        }
        missing
    }
}

/// The unsupported-browser message (AL-WEB-07).
///
/// Names what is missing and what would work, and says plainly that the
/// rest of the app does not depend on it: a browser without Web Serial is
/// not a broken browser, and the message must not read like a fault.
#[must_use]
pub fn unsupported_message(caps: Capabilities) -> String {
    let missing = caps.missing();
    let (list, verb) = match missing.split_last() {
        None => return String::new(),
        Some((last, [])) => ((*last).to_owned(), "is"),
        Some((last, head)) => (format!("{} and {last}", head.join(", ")), "are"),
    };
    format!(
        "this browser cannot deploy from the page: {list} {verb} unavailable here. \
         In-page deploy needs Chrome or Edge on the desktop — no other browser \
         (Safari, Firefox, anything on iOS) implements Web Serial or JSPI. \
         Everything else works as usual: editing, simulation and payload \
         generation are all in-page, and the generated image can be flashed \
         from the desktop with `aluda deploy`."
    )
}

/// Lower-case hex of `bytes` — how every digest in this pane is shown.
#[must_use]
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// An image, its digest and its binding record: everything the device
/// needs, and exactly what gets signed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DeployRequest {
    /// The patched payload image, byte for byte as it will be stored.
    pub image: Vec<u8>,
    /// The `binding.bin` record mapping the payload's channels to keys.
    pub binding: Vec<u8>,
    /// SHA-256 of [`Self::image`], as the loader computes it.
    pub sha256: [u8; 32],
    /// Passphrase for the encrypted backup of a key this browser does
    /// not have yet; empty means "do not create one".
    ///
    /// Carried here rather than left to the JS side because the one
    /// thing a page must not do is invent it. Middleware's
    /// `createSigningKey` generates the key extractable inside that one
    /// call, encrypts the private key under this passphrase, and stores
    /// a non-extractable re-import; with no passphrase it refuses,
    /// because a non-extractable key cannot be escrowed afterwards and
    /// losing it means a trip to the board with BOOT held. A key
    /// already in the store is used as it is and this is ignored.
    pub passphrase: String,
}

/// What a finished deploy did, as the device and the key store reported it.
///
/// Every field is optional because an unsigned upload (an unclaimed board,
/// or firmware predating `sys/trust`) legitimately has no version and no
/// fingerprint — see middleware's `trust/wire.ts` `planUpload`.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct DeployOutcome {
    /// Trust version stamped into the signed commit, when signed.
    pub version: Option<u32>,
    /// Fingerprint of the signing key (16 hex digits), when signed.
    pub fingerprint: Option<String>,
    /// The device's node id, when it reported one.
    pub node_id: Option<String>,
}

/// One step of a deploy, delivered by polling (never by blocking).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DeployEvent {
    /// `done` of `total` bytes acknowledged by the device.
    Progress {
        /// Bytes the device has acknowledged.
        done: usize,
        /// Bytes in the image.
        total: usize,
    },
    /// A human-readable step note ("claiming the device", "signed").
    Note(String),
    /// The deploy finished.
    Done(DeployOutcome),
    /// The deploy did not finish, with the reason as the user should see it.
    Failed(String),
}

/// The signing-and-uploading half of a deploy.
///
/// Implementors must not block: [`Self::start`] kicks work off and
/// [`Self::poll`] returns whatever has happened since the last call, one
/// event per call, draining to `None`.
pub trait DeployBackend {
    /// What this browser can do (queried every frame; must stay cheap).
    fn capabilities(&self) -> Capabilities;

    /// Begin signing and uploading `req`. Progress arrives via
    /// [`Self::poll`]; a backend that cannot deploy at all reports that as
    /// a [`DeployEvent::Failed`] rather than refusing silently.
    fn start(&mut self, req: DeployRequest);

    /// The next event, or `None` when nothing has happened since the last
    /// call.
    fn poll(&mut self) -> Option<DeployEvent>;
}

/// Where the prebuilt template image comes from.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TemplateSource {
    /// This target's production source: `payload-template.wasm` fetched
    /// relative to the page on wasm32, `$ALUDA_PAYLOAD_TEMPLATE` natively.
    Production,
    /// Bytes supplied directly, with a provenance string to display. Used
    /// by the tests, and by any future "open a template file" action.
    Bytes {
        /// Where these bytes came from, for the provenance line.
        origin: String,
        /// The template image.
        bytes: Vec<u8>,
    },
}

/// Page-relative URL of the template image on wasm32. `trunk` copies the
/// built template into `dist/` under this name.
pub const PAGE_TEMPLATE_URL: &str = "payload-template.wasm";

/// Environment variable naming the template image for the desktop build.
pub const TEMPLATE_ENV: &str = "ALUDA_PAYLOAD_TEMPLATE";

/// A validated template: its bytes, where they came from, their digest and
/// the offset [`aluda_payload_image::locate`] found the parameter block at.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LoadedTemplate {
    /// Provenance, as shown in the pane.
    pub origin: String,
    /// The template image.
    pub bytes: Vec<u8>,
    /// Offset of the 56-byte parameter block.
    pub offset: usize,
    /// SHA-256 of the template itself.
    pub sha256: [u8; 32],
}

/// How far the template has got.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TemplateState {
    /// Not loaded yet (or in flight, on wasm32).
    Loading,
    /// Loaded and located.
    Ready(LoadedTemplate),
    /// Not usable, with the reason as the user should see it — an
    /// [`ImageError`]'s own words when the bytes were the problem.
    Failed(String),
}

/// The template image, loaded once and then held.
///
/// Loading is a polled state machine rather than a call that returns
/// bytes: on wasm32 it is a `fetch`, which the frame loop cannot await.
pub struct Template {
    source: TemplateSource,
    state: TemplateState,
    /// wasm32 only: where the spawned fetch leaves its result.
    #[cfg(target_arch = "wasm32")]
    pending: Option<std::rc::Rc<std::cell::RefCell<Option<Result<Vec<u8>, String>>>>>,
}

impl Template {
    /// A template to be loaded from `source`.
    #[must_use]
    pub fn new(source: TemplateSource) -> Self {
        Self {
            source,
            state: TemplateState::Loading,
            #[cfg(target_arch = "wasm32")]
            pending: None,
        }
    }

    /// A template from bytes already in hand (tests; a dropped file).
    #[must_use]
    pub fn from_bytes(origin: impl Into<String>, bytes: Vec<u8>) -> Self {
        Self::new(TemplateSource::Bytes {
            origin: origin.into(),
            bytes,
        })
    }

    /// How far loading has got.
    #[must_use]
    pub fn state(&self) -> &TemplateState {
        &self.state
    }

    /// The loaded template, if it loaded and located.
    #[must_use]
    pub fn loaded(&self) -> Option<&LoadedTemplate> {
        match &self.state {
            TemplateState::Ready(t) => Some(t),
            _ => None,
        }
    }

    /// Validate `bytes` and record the result.
    ///
    /// `locate` is the gate: bytes whose parameter block is absent or
    /// ambiguous are refused here, before anything offers to sign them.
    fn accept(&mut self, origin: String, bytes: Vec<u8>) {
        self.state = match aluda_payload_image::locate(&bytes) {
            Ok(offset) => TemplateState::Ready(LoadedTemplate {
                origin,
                sha256: image_sha256(&bytes),
                bytes,
                offset,
            }),
            // The ImageError text is the refusal, verbatim; the origin is
            // prepended so the user knows which file is being refused.
            Err(e) => TemplateState::Failed(format!("{origin}: {e}")),
        };
    }

    /// Advance loading by whatever can be done this frame.
    pub fn poll(&mut self, ctx: &egui::Context) {
        if !matches!(self.state, TemplateState::Loading) {
            return;
        }
        if let TemplateSource::Bytes { origin, bytes } = &self.source {
            let (origin, bytes) = (origin.clone(), bytes.clone());
            self.accept(origin, bytes);
            return;
        }
        self.poll_production(ctx);
    }

    /// Native production source: a path in [`TEMPLATE_ENV`].
    #[cfg(not(target_arch = "wasm32"))]
    fn poll_production(&mut self, _ctx: &egui::Context) {
        let Some(path) = std::env::var_os(TEMPLATE_ENV).filter(|p| !p.is_empty()) else {
            self.state = TemplateState::Failed(format!(
                "no payload template: set {TEMPLATE_ENV} to a `payload.wasm` built \
                 by `aluda build --template` (the desktop build has no page to \
                 fetch one from)"
            ));
            return;
        };
        let shown = path.to_string_lossy().into_owned();
        match std::fs::read(&path) {
            Ok(bytes) => self.accept(format!("{TEMPLATE_ENV}={shown}"), bytes),
            Err(e) => {
                self.state = TemplateState::Failed(format!("cannot read {shown}: {e}"));
            }
        }
    }

    /// wasm32 production source: fetched next to the page.
    #[cfg(target_arch = "wasm32")]
    fn poll_production(&mut self, ctx: &egui::Context) {
        let Some(slot) = self.pending.clone() else {
            // First poll: start the fetch and keep repainting until it
            // lands (the frame loop cannot await it).
            let slot = std::rc::Rc::new(std::cell::RefCell::new(None));
            self.pending = Some(slot.clone());
            let ctx = ctx.clone();
            wasm_bindgen_futures::spawn_local(async move {
                let got = web::fetch_bytes(PAGE_TEMPLATE_URL).await;
                *slot.borrow_mut() = Some(got);
                ctx.request_repaint();
            });
            return;
        };
        let Some(got) = slot.borrow_mut().take() else {
            ctx.request_repaint();
            return;
        };
        match got {
            Ok(bytes) => self.accept(format!("{PAGE_TEMPLATE_URL} (fetched by the page)"), bytes),
            Err(e) => {
                self.state =
                    TemplateState::Failed(format!("cannot fetch {PAGE_TEMPLATE_URL}: {e}"));
            }
        }
    }
}

/// A generated payload: the bytes, their digest and the binding record.
///
/// Not `Eq`: [`CtrlParams`] is seven `f64`s. Comparisons in the tests are
/// over the bytes, which are exact.
#[derive(Debug, Clone, PartialEq)]
pub struct Generated {
    /// The parameters the image was patched to.
    pub params: CtrlParams,
    /// The deployable image.
    pub image: Vec<u8>,
    /// SHA-256 of [`Self::image`].
    pub sha256: [u8; 32],
    /// The `binding.bin` record for that digest.
    pub binding: Vec<u8>,
}

impl Generated {
    /// Patch `template` to `params` and encode the standard binding.
    ///
    /// # Errors
    ///
    /// Whatever [`aluda_payload_image::patch`] or
    /// [`aluda_payload_image::standard_binding`] refuses.
    pub fn produce(template: &[u8], params: CtrlParams) -> Result<Self, ImageError> {
        let image = patch(template, &params)?;
        let sha256 = image_sha256(&image);
        let binding = standard_binding(sha256)?;
        Ok(Self {
            params,
            image,
            sha256,
            binding,
        })
    }

    /// The request this payload would be deployed as, with the
    /// passphrase a first-use key creation needs.
    #[must_use]
    pub fn request(&self, passphrase: &str) -> DeployRequest {
        DeployRequest {
            image: self.image.clone(),
            binding: self.binding.clone(),
            sha256: self.sha256,
            passphrase: passphrase.to_owned(),
        }
    }
}

/// Everything the Deploy pane holds between frames.
pub struct DeployState {
    /// Who signs and uploads.
    pub backend: Box<dyn DeployBackend>,
    /// The template image the payload is patched from.
    pub template: Template,
    /// Which model scenario's overrides the parameters resolve with;
    /// `None` is the model's own parameters, unmodified.
    pub scenario: Option<String>,
    /// The last generated payload, if any.
    pub generated: Option<Generated>,
    /// Why the last generate attempt produced nothing.
    pub gen_error: Option<String>,
    /// `(done, total)` bytes of the deploy in flight.
    pub progress: Option<(usize, usize)>,
    /// Step notes of the deploy in flight, in arrival order.
    pub notes: Vec<String>,
    /// The finished deploy's outcome, or its failure text.
    pub result: Option<Result<DeployOutcome, String>>,
    /// Whether a deploy is running.
    pub in_flight: bool,
    /// Passphrase for a first-use key's encrypted backup, as typed.
    ///
    /// Kept in memory for the session only, and never stored: it
    /// protects the backup file, and a copy of it beside that file would
    /// make the encryption decorative.
    pub passphrase: String,
}

impl DeployState {
    /// The production state for this target: the real backend and the
    /// target's own template source.
    #[must_use]
    pub fn new() -> Self {
        Self::with(default_backend(), Template::new(TemplateSource::Production))
    }

    /// A state over an explicit backend and template (tests; a future
    /// "deploy to this other thing" action).
    #[must_use]
    pub fn with(backend: Box<dyn DeployBackend>, template: Template) -> Self {
        Self {
            backend,
            template,
            scenario: None,
            generated: None,
            gen_error: None,
            progress: None,
            notes: Vec::new(),
            result: None,
            in_flight: false,
            passphrase: String::new(),
        }
    }

    /// Advance the template load and drain the backend's events.
    ///
    /// Called once per frame from [`crate::AludaApp::show`] — not from the
    /// pane — so a deploy keeps making progress while the user looks at
    /// another tab.
    pub fn poll(&mut self, ctx: &egui::Context) {
        self.template.poll(ctx);
        while let Some(event) = self.backend.poll() {
            match event {
                DeployEvent::Progress { done, total } => self.progress = Some((done, total)),
                DeployEvent::Note(text) => self.notes.push(text),
                DeployEvent::Done(outcome) => {
                    self.in_flight = false;
                    self.result = Some(Ok(outcome));
                }
                DeployEvent::Failed(text) => {
                    self.in_flight = false;
                    self.result = Some(Err(text));
                }
            }
        }
        if self.in_flight {
            // Events arrive from JS promises, outside the frame loop.
            ctx.request_repaint();
        }
    }

    /// Patch the template to `params`, recording the image or the refusal.
    ///
    /// The refusal is [`ImageError`]'s own `Display` text: those messages
    /// say what to rebuild, so paraphrasing them loses the instruction.
    pub fn generate(&mut self, params: CtrlParams) {
        let produced = match self.template.loaded() {
            Some(template) => {
                Generated::produce(&template.bytes, params).map_err(|e| e.to_string())
            }
            // Unreachable from the pane (the action only exists once the
            // template is Ready), but reported rather than ignored.
            None => Err("no payload template is loaded".to_owned()),
        };
        match produced {
            Ok(generated) => {
                self.generated = Some(generated);
                self.gen_error = None;
            }
            Err(text) => {
                self.generated = None;
                self.gen_error = Some(text);
            }
        }
    }

    /// Hand the generated payload to the backend to sign and upload.
    pub fn deploy(&mut self) {
        let Some(generated) = &self.generated else {
            // Same as `generate`: the pane gates the action on a payload
            // existing, so this is a belt-and-braces refusal.
            self.result = Some(Err(
                "nothing to deploy: generate the payload first".to_owned()
            ));
            return;
        };
        self.progress = None;
        self.notes.clear();
        self.result = None;
        self.in_flight = true;
        self.backend.start(generated.request(&self.passphrase));
    }
}

impl Default for DeployState {
    fn default() -> Self {
        Self::new()
    }
}

/// The controller parameters the payload would carry.
///
/// Resolution reuses the simulator's, rather than re-reading the TOML:
/// start from the reference base set
/// ([`aluda_sim::robot::default_params`], §2.4), overlay the model's own
/// flattened parameters (`aluda_ir::Ir::params`, the same dotted paths —
/// so an edit in the Editor pane moves these numbers), apply the selected
/// scenario's overrides, then read the seven paths. That is exactly
/// `aluda-sil`'s `ctrl_params_for` (`crates/aluda-sil/src/lib.rs:469`,
/// private there) plus the model overlay, with the same fallbacks
/// `aluda_sim::robot::GoToGoalController::step` uses, so the pane can
/// never show a parameter set the simulator would not run.
///
/// Scenario overrides come from the parsed model (as the Scenarios pane's
/// sweeps section takes them), not from
/// `aluda_sim::robot::reference_scenarios`, so a model that renames or
/// retunes a scenario deploys what it says.
#[must_use]
pub fn resolved_params(state: &AppState) -> CtrlParams {
    let mut p = aluda_sim::robot::default_params();
    if let Some(ir) = &state.ir {
        for (path, value) in &ir.params {
            p.set(path, *value);
        }
    }
    if let Some(scenario) = selected_scenario(state) {
        for o in &scenario.overrides {
            p.set(&o.path, o.value);
        }
    }
    let d = CtrlParams::DEFAULT;
    CtrlParams {
        r: p.get("plant.r").unwrap_or(d.r),
        track: p.get("plant.track").unwrap_or(d.track),
        kv: p.get("controller.kv").unwrap_or(d.kv),
        kw: p.get("controller.kw").unwrap_or(d.kw),
        vmax: p.get("controller.vmax").unwrap_or(d.vmax),
        wmax: p.get("controller.wmax").unwrap_or(d.wmax),
        rho_gate: p.get("controller.rho_gate").unwrap_or(d.rho_gate),
    }
}

/// The model scenario [`DeployState::scenario`] names, if the model has it.
#[must_use]
pub fn selected_scenario(state: &AppState) -> Option<&aluda_model::Scenario> {
    let name = state.deploy.scenario.as_deref()?;
    state
        .model
        .as_ref()?
        .scenarios
        .iter()
        .find(|s| s.name == name)
}

/// The backend this target actually deploys with.
#[must_use]
pub fn default_backend() -> Box<dyn DeployBackend> {
    #[cfg(target_arch = "wasm32")]
    return Box::new(web::WebDeploy::new());
    #[cfg(not(target_arch = "wasm32"))]
    return Box::new(native::NativeDeploy::default());
}

/// Why the desktop build does not deploy from this pane.
#[cfg(not(target_arch = "wasm32"))]
pub const NATIVE_REFUSAL: &str = "the desktop build has no Web Serial: deploy from a \
     Chrome or Edge page, or run `aluda deploy` (rungs C5/C6), which signs and uploads \
     the same bytes over the serial loader or the mTLS mesh";

/// The desktop backend: no Web Serial, no JSPI, and a `start` that says
/// where deploying from the desktop actually happens.
///
/// This is not a stub standing in for missing work — the desktop binary
/// genuinely has no browser API to use, and `aluda deploy` is the real
/// path there. It is also what makes `unsupported_browser_is_reported`
/// run on a test runner with no browser at all.
#[cfg(not(target_arch = "wasm32"))]
mod native {
    use std::collections::VecDeque;

    use super::{Capabilities, DeployBackend, DeployEvent, DeployRequest, NATIVE_REFUSAL};

    /// See the module docs.
    #[derive(Default)]
    pub struct NativeDeploy {
        events: VecDeque<DeployEvent>,
    }

    impl DeployBackend for NativeDeploy {
        fn capabilities(&self) -> Capabilities {
            Capabilities::NONE
        }

        fn start(&mut self, _req: DeployRequest) {
            self.events
                .push_back(DeployEvent::Failed(NATIVE_REFUSAL.to_owned()));
        }

        fn poll(&mut self) -> Option<DeployEvent> {
            self.events.pop_front()
        }
    }
}

/// The browser backend: middleware's own browser deploy code, reached
/// through one small JavaScript module.
#[cfg(target_arch = "wasm32")]
mod web {
    use std::cell::{Cell, RefCell};
    use std::collections::VecDeque;
    use std::rc::Rc;

    use wasm_bindgen::JsCast as _;
    use wasm_bindgen::prelude::*;

    use super::{Capabilities, DeployBackend, DeployEvent, DeployOutcome, DeployRequest};

    /// The JavaScript side of the deploy seam.
    ///
    /// Nothing here reimplements signing or uploading: middleware's
    /// browser code already does all of it
    /// (`web/src/device/upload.ts` `trustedUpload`, which reads
    /// `sys/trust/info`, decides signed vs unsigned vs refuse via
    /// `web/src/trust/wire.ts` `planUpload`, signs the commit with
    /// `web/src/trust/crypto.ts` `signImage` and installs the binding
    /// record with `web/src/device/binding.ts` `installBinding`; the
    /// signing key comes from `web/src/trust/keyStore.ts`). This module
    /// declares the boundary and nothing else.
    ///
    /// # The contract `aluda-deploy.js` must satisfy
    ///
    /// ```text
    /// export function aludaCapabilities(): {
    ///   webSerial: boolean;      // "serial" in navigator
    ///   jspi: boolean;           // typeof WebAssembly.Suspending === "function"
    ///   secureContext: boolean;  // globalThis.isSecureContext
    /// };
    ///
    /// export type AludaDeployEvent =
    ///   | { kind: "progress"; done: number; total: number }
    ///   | { kind: "note"; text: string }
    ///   | { kind: "done"; version?: number; fingerprint?: string; nodeId?: string }
    ///   | { kind: "failed"; text: string };
    ///
    /// export function aludaDeploy(
    ///   image: Uint8Array,
    ///   binding: Uint8Array,
    ///   onEvent: (e: AludaDeployEvent) => void,
    ///   passphrase?: string,
    /// ): Promise<unknown>;
    /// ```
    ///
    /// The promise's resolved value is ignored: the outcome is the `done`
    /// event, so the one source of truth is the event stream.
    ///
    /// Rules the Rust side relies on:
    ///
    /// * `aludaCapabilities` is **synchronous**, pure and cheap: it is
    ///   called every frame. It must never throw — report an absent API as
    ///   `false`, not as an exception.
    /// * `aludaDeploy` emits exactly one terminal event, `done` or
    ///   `failed`, and emits it before the promise settles. A promise that
    ///   resolves without a terminal event, or rejects, is reported to the
    ///   user as a failure (the rejection's `message` when it has one).
    /// * `onEvent` is called synchronously from the JS side; every event
    ///   is queued and consumed on a later frame, so the callback must not
    ///   expect a return value and must not be retained after the promise
    ///   settles (the Rust closure is dropped then).
    /// * `progress.done` counts bytes of `image` the device has
    ///   acknowledged and `total` is `image.length` — the numbers
    ///   `uploadPayload`'s `onProgress` already reports.
    /// * `failed.text` is shown to the user verbatim, so it carries
    ///   middleware's own wording (`UploadError`, `TrustRefusal`), not a
    ///   paraphrase: those messages say what to do next.
    /// * `image` is the exact bytes to store (the digest the device signs
    ///   is over them); `binding` is the encoded binding record for that
    ///   digest, to install with `installBinding`.
    /// * Port selection, claiming and any confirm-unsigned prompt belong
    ///   to the JS side. `aludaDeploy` is called from the frame loop
    ///   shortly after the user's click, so a `navigator.serial.requestPort`
    ///   it makes runs inside that activation window; reusing an
    ///   already-granted port is preferred.
    /// * Whether middleware's deploy bundle (`mw-deploy.js`, which
    ///   `aluda-deploy.js` imports lazily) is beside the page is **not** a
    ///   capability: a missing bundle is how the page was built, not what
    ///   the browser can do, and it arrives as a terminal `failed` event
    ///   instead. The Rust side therefore never shows "unsupported
    ///   browser" for a missing file.
    ///
    /// The fourth argument is the passphrase from
    /// [`DeployRequest::passphrase`], used only when this browser holds no
    /// signing key yet: middleware refuses to create a key it cannot back
    /// up, because a non-extractable key cannot be escrowed afterwards.
    /// It is passed as an empty string when the user left the field
    /// blank, which `aluda-deploy.js` treats as "do not create one", so a
    /// first deploy from a fresh profile fails with middleware's own
    /// wording rather than quietly storing an unbacked-up key.
    ///
    /// The module is declared with `raw_module`, so its path is resolved
    /// by the browser relative to the wasm-bindgen glue in `dist/` — where
    /// `index.html`'s `rel="copy-file"` puts `aluda-deploy.js` — rather
    /// than by wasm-bindgen at build time. One copy of the file, the one
    /// the page ships, and a Rust side that compiles either way.
    #[wasm_bindgen(raw_module = "./aluda-deploy.js")]
    extern "C" {
        #[wasm_bindgen(js_name = "aludaCapabilities")]
        fn aluda_capabilities() -> JsValue;

        #[wasm_bindgen(js_name = "aludaDeploy")]
        fn aluda_deploy(
            image: js_sys::Uint8Array,
            binding: js_sys::Uint8Array,
            on_event: &js_sys::Function,
            passphrase: &str,
        ) -> js_sys::Promise;
    }

    /// A field of a JS object, or `JsValue::UNDEFINED`.
    fn field(obj: &JsValue, name: &str) -> JsValue {
        js_sys::Reflect::get(obj, &JsValue::from_str(name)).unwrap_or(JsValue::UNDEFINED)
    }

    /// A string field, or `None` when absent or not a string.
    fn string_field(obj: &JsValue, name: &str) -> Option<String> {
        field(obj, name).as_string()
    }

    /// A non-negative integer field, saturating; `0` when absent.
    fn usize_field(obj: &JsValue, name: &str) -> usize {
        let n = field(obj, name).as_f64().unwrap_or(0.0);
        if n.is_finite() && n > 0.0 {
            n as usize
        } else {
            0
        }
    }

    /// Readable text for a rejected promise or a thrown value.
    fn js_error_text(e: &JsValue) -> String {
        if let Some(s) = e.as_string() {
            return s;
        }
        if let Some(s) = string_field(e, "message") {
            return s;
        }
        format!("{e:?}")
    }

    /// One `AludaDeployEvent` as the Rust side sees it.
    fn parse_event(value: &JsValue) -> DeployEvent {
        let kind = string_field(value, "kind").unwrap_or_default();
        match kind.as_str() {
            "progress" => DeployEvent::Progress {
                done: usize_field(value, "done"),
                total: usize_field(value, "total"),
            },
            "note" => DeployEvent::Note(string_field(value, "text").unwrap_or_default()),
            "done" => DeployEvent::Done(DeployOutcome {
                version: field(value, "version")
                    .as_f64()
                    .filter(|v| v.is_finite() && *v >= 0.0)
                    .map(|v| v as u32),
                fingerprint: string_field(value, "fingerprint"),
                node_id: string_field(value, "nodeId"),
            }),
            "failed" => DeployEvent::Failed(
                string_field(value, "text")
                    .unwrap_or_else(|| "the deploy failed without a reason".to_owned()),
            ),
            // Contract drift, not a reason to fail an upload that may
            // already have happened: shown as a note and nothing more.
            other => DeployEvent::Note(format!("unrecognised deploy event `{other}`")),
        }
    }

    /// Fetch `url` relative to the page (used for the template image).
    pub(super) async fn fetch_bytes(url: &str) -> Result<Vec<u8>, String> {
        let window = web_sys::window().ok_or_else(|| "no window".to_owned())?;
        let response = wasm_bindgen_futures::JsFuture::from(window.fetch_with_str(url))
            .await
            .map_err(|e| js_error_text(&e))?
            .dyn_into::<web_sys::Response>()
            .map_err(|_| "fetch did not return a Response".to_owned())?;
        if !response.ok() {
            return Err(format!(
                "HTTP {} {}",
                response.status(),
                response.status_text()
            ));
        }
        let buffer = wasm_bindgen_futures::JsFuture::from(
            response.array_buffer().map_err(|e| js_error_text(&e))?,
        )
        .await
        .map_err(|e| js_error_text(&e))?;
        Ok(js_sys::Uint8Array::new(&buffer).to_vec())
    }

    /// Browser backend: see the extern block's contract.
    pub struct WebDeploy {
        events: Rc<RefCell<VecDeque<DeployEvent>>>,
        /// Whether a terminal event was seen, so a settling promise does
        /// not report a second outcome.
        terminal: Rc<Cell<bool>>,
    }

    impl WebDeploy {
        /// An idle backend.
        pub fn new() -> Self {
            Self {
                events: Rc::new(RefCell::new(VecDeque::new())),
                terminal: Rc::new(Cell::new(false)),
            }
        }
    }

    impl DeployBackend for WebDeploy {
        fn capabilities(&self) -> Capabilities {
            let caps = aluda_capabilities();
            Capabilities {
                web_serial: field(&caps, "webSerial").as_bool().unwrap_or(false),
                jspi: field(&caps, "jspi").as_bool().unwrap_or(false),
                secure_context: field(&caps, "secureContext").as_bool().unwrap_or(false),
            }
        }

        fn start(&mut self, req: DeployRequest) {
            self.terminal.set(false);
            let sink = Rc::clone(&self.events);
            let seen = Rc::clone(&self.terminal);
            let on_event = Closure::<dyn FnMut(JsValue)>::new(move |value: JsValue| {
                let event = parse_event(&value);
                if matches!(event, DeployEvent::Done(_) | DeployEvent::Failed(_)) {
                    seen.set(true);
                }
                sink.borrow_mut().push_back(event);
            });
            let promise = aluda_deploy(
                js_sys::Uint8Array::from(req.image.as_slice()),
                js_sys::Uint8Array::from(req.binding.as_slice()),
                on_event.as_ref().unchecked_ref(),
                &req.passphrase,
            );
            let events = Rc::clone(&self.events);
            let terminal = Rc::clone(&self.terminal);
            wasm_bindgen_futures::spawn_local(async move {
                let settled = wasm_bindgen_futures::JsFuture::from(promise).await;
                // The closure must outlive the promise it was passed to.
                drop(on_event);
                if terminal.get() {
                    return;
                }
                let text = match settled {
                    Err(e) => js_error_text(&e),
                    Ok(_) => "the deploy helper finished without reporting a result".to_owned(),
                };
                events.borrow_mut().push_back(DeployEvent::Failed(text));
            });
        }

        fn poll(&mut self) -> Option<DeployEvent> {
            self.events.borrow_mut().pop_front()
        }
    }
}

/// Requests a [`FakeBackend`] was asked to deploy.
///
/// Shared, because the backend itself lives inside the app under test
/// behind a `Box<dyn DeployBackend>`: the handle is how a test asserts
/// that the pane deployed exactly the bytes it displayed.
pub type FakeRequests = std::rc::Rc<std::cell::RefCell<Vec<DeployRequest>>>;

/// The test double: settable capabilities and a scripted event queue.
///
/// Public rather than `#[cfg(test)]` so the egui_kittest integration tests
/// (a separate crate) can drive the pane's deploy branches without a
/// browser. It is never constructed by the app itself.
pub struct FakeBackend {
    capabilities: Capabilities,
    events: std::collections::VecDeque<DeployEvent>,
    requests: FakeRequests,
}

impl FakeBackend {
    /// A backend with the given capabilities and no scripted events.
    #[must_use]
    pub fn new(capabilities: Capabilities) -> Self {
        Self {
            capabilities,
            events: std::collections::VecDeque::new(),
            requests: FakeRequests::default(),
        }
    }

    /// A backend that will emit `events` once `start` is called.
    #[must_use]
    pub fn scripted(capabilities: Capabilities, events: Vec<DeployEvent>) -> Self {
        Self {
            events: events.into(),
            ..Self::new(capabilities)
        }
    }

    /// A handle on the requests this backend is asked to deploy.
    #[must_use]
    pub fn requests(&self) -> FakeRequests {
        std::rc::Rc::clone(&self.requests)
    }
}

impl DeployBackend for FakeBackend {
    fn capabilities(&self) -> Capabilities {
        self.capabilities
    }

    fn start(&mut self, req: DeployRequest) {
        self.requests.borrow_mut().push(req);
    }

    fn poll(&mut self) -> Option<DeployEvent> {
        // Events stay queued until a deploy actually starts, so no test
        // can see progress the pane could not have asked for.
        if self.requests.borrow().is_empty() {
            return None;
        }
        self.events.pop_front()
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

    use aluda_payload_image::{PARAM_BLOCK_LEN, TEMPLATE_PARAMS, param_block};

    use super::*;

    /// A stand-in template: the sentinel parameter block surrounded by
    /// filler, which is all [`aluda_payload_image::locate`] looks for.
    ///
    /// A *real* template image is not needed to test this crate: that a
    /// patched real image equals a baked build of the same parameters is
    /// proven by `template_patching_equals_a_baked_build` in
    /// `aluda-codegen-wasm` and by the SIL rung C3 gate, which run the
    /// toolchain. Here the question is only whether the pane patches the
    /// bytes it was given and shows what it produced.
    fn fake_template() -> Vec<u8> {
        let mut bytes = vec![0xAAu8; 64];
        bytes.extend_from_slice(&param_block(&TEMPLATE_PARAMS));
        bytes.extend_from_slice(&[0xBBu8; 32]);
        bytes
    }

    #[test]
    fn capabilities_name_what_is_missing() {
        assert!(Capabilities::ALL.can_deploy());
        assert!(Capabilities::ALL.missing().is_empty());
        assert_eq!(
            Capabilities::NONE.missing(),
            vec![
                "Web Serial",
                "JSPI",
                "a secure context (https or localhost)"
            ]
        );
        // Each capability alone is not enough.
        let serial_only = Capabilities {
            web_serial: true,
            ..Capabilities::NONE
        };
        assert!(!serial_only.can_deploy());
        assert_eq!(
            serial_only.missing(),
            vec!["JSPI", "a secure context (https or localhost)"]
        );
        let no_jspi = Capabilities {
            jspi: false,
            ..Capabilities::ALL
        };
        assert!(!no_jspi.can_deploy());
        assert_eq!(no_jspi.missing(), vec!["JSPI"]);
    }

    /// AL-WEB-07: the message names what is missing and the browser that
    /// would work, and reads as a limitation rather than a failure.
    #[test]
    fn the_unsupported_message_names_the_browser_and_the_gap() {
        let text = unsupported_message(Capabilities::NONE);
        assert!(
            text.contains(
                "Web Serial, JSPI and a secure context (https or localhost) are unavailable"
            ),
            "all three gaps are listed, and read as plural: {text}"
        );
        assert!(text.contains("Chrome or Edge on the desktop"));
        assert!(text.contains("`aluda deploy`"));
        assert!(!text.contains("error"), "not phrased as a failure: {text}");

        // One gap reads as one gap.
        let one = unsupported_message(Capabilities {
            jspi: false,
            ..Capabilities::ALL
        });
        assert!(one.starts_with("this browser cannot deploy from the page: JSPI is unavailable"));

        // A capable browser has nothing to say.
        assert_eq!(unsupported_message(Capabilities::ALL), "");
    }

    #[test]
    fn hex_is_lower_case_and_two_digits_per_byte() {
        assert_eq!(hex(&[0x00, 0x0f, 0xa0, 0xff]), "000fa0ff");
        assert_eq!(hex(&[]), "");
        assert_eq!(hex(&image_sha256(b"abc")).len(), 64);
    }

    #[test]
    fn a_template_from_bytes_locates_its_parameter_block() {
        let ctx = egui::Context::default();
        let mut template = Template::from_bytes("test bytes", fake_template());
        assert!(matches!(template.state(), TemplateState::Loading));
        template.poll(&ctx);
        let loaded = template.loaded().expect("the fake template must locate");
        assert_eq!(loaded.offset, 64);
        assert_eq!(loaded.origin, "test bytes");
        assert_eq!(loaded.sha256, image_sha256(&fake_template()));
        // Polling again is a no-op, not a reload.
        template.poll(&ctx);
        assert_eq!(template.loaded().map(|t| t.offset), Some(64));
    }

    #[test]
    fn a_template_without_the_block_is_refused_in_the_errors_own_words() {
        let ctx = egui::Context::default();
        let mut template = Template::from_bytes("garbage", vec![0u8; 300]);
        template.poll(&ctx);
        assert!(template.loaded().is_none());
        let TemplateState::Failed(text) = template.state() else {
            panic!(
                "bytes with no parameter block must fail: {:?}",
                template.state()
            );
        };
        assert!(text.starts_with("garbage: "), "{text}");
        assert!(
            text.contains(&ImageError::BlockMissing.to_string()),
            "{text}"
        );
    }

    #[test]
    fn an_ambiguous_template_is_refused_too() {
        let ctx = egui::Context::default();
        let mut doubled = fake_template();
        doubled.extend_from_slice(&param_block(&TEMPLATE_PARAMS));
        let mut template = Template::from_bytes("doubled", doubled);
        template.poll(&ctx);
        let TemplateState::Failed(text) = template.state() else {
            panic!("an ambiguous template must fail");
        };
        assert!(
            text.contains(&ImageError::BlockAmbiguous { found: 2 }.to_string()),
            "{text}"
        );
    }

    /// Natively, the production template comes from
    /// `$ALUDA_PAYLOAD_TEMPLATE`. The test asserts the right thing in
    /// either environment rather than depending on one: unset must refuse
    /// with instructions, set must load the file it names.
    #[test]
    fn the_native_production_template_reports_a_missing_path() {
        let ctx = egui::Context::default();
        let mut template = Template::new(TemplateSource::Production);
        template.poll(&ctx);
        let set = std::env::var_os(TEMPLATE_ENV).filter(|p| !p.is_empty());
        match (set, template.state()) {
            // The usual run: a refusal naming the variable and saying how
            // to produce a template.
            (None, TemplateState::Failed(text)) => {
                assert!(text.contains(TEMPLATE_ENV), "{text}");
                assert!(text.contains("aluda build --template"), "{text}");
            }
            // Exported (some runs do): the real template loads, and the
            // provenance line names the path it came from.
            (Some(path), TemplateState::Ready(loaded)) => {
                assert_eq!(
                    loaded.origin,
                    format!("{TEMPLATE_ENV}={}", path.to_string_lossy())
                );
                assert_eq!(loaded.sha256, image_sha256(&loaded.bytes));
                assert!(loaded.offset + PARAM_BLOCK_LEN <= loaded.bytes.len());
            }
            // Exported, but not a template (or unreadable): refused, and
            // the message names the file so it can be fixed.
            (Some(path), TemplateState::Failed(text)) => {
                assert!(text.contains(&*path.to_string_lossy()), "{text}");
                // And only because it is not a template: a locatable one
                // at that path must have reached `Ready` above, which is
                // what makes this test's pass meaningful when the
                // variable points at a real image.
                let bytes = std::fs::read(&path).unwrap_or_default();
                assert!(
                    aluda_payload_image::locate(&bytes).is_err(),
                    "a locatable template must load, not fail: {text}"
                );
            }
            (_, state) => panic!("the native load is synchronous: {state:?}"),
        }
    }

    #[test]
    fn generated_payload_is_the_patch_plus_the_binding() {
        let template = fake_template();
        let params = CtrlParams::DEFAULT;
        let generated = Generated::produce(&template, params).unwrap();
        assert_eq!(generated.image, patch(&template, &params).unwrap());
        assert_eq!(generated.sha256, image_sha256(&generated.image));
        assert_eq!(
            generated.binding,
            standard_binding(generated.sha256).unwrap()
        );
        assert_eq!(generated.image.len(), template.len());
        // The block really moved: the template's own values are gone.
        assert_ne!(
            &generated.image[64..64 + PARAM_BLOCK_LEN],
            &template[64..64 + PARAM_BLOCK_LEN]
        );
        let request = generated.request("a long enough passphrase");
        assert_eq!(request.image, generated.image);
        assert_eq!(request.binding, generated.binding);
        assert_eq!(request.sha256, generated.sha256);
        assert_eq!(request.passphrase, "a long enough passphrase");
        // An empty passphrase is carried as such: middleware reads it as
        // "do not create a key", and refusing is the right answer.
        assert_eq!(generated.request("").passphrase, "");
    }

    #[test]
    fn producing_from_bytes_that_are_not_a_template_refuses() {
        assert_eq!(
            Generated::produce(&[0u8; 100], CtrlParams::DEFAULT),
            Err(ImageError::BlockMissing)
        );
    }

    #[test]
    fn generate_without_a_template_reports_instead_of_panicking() {
        let ctx = egui::Context::default();
        let mut state = DeployState::with(
            Box::new(FakeBackend::new(Capabilities::ALL)),
            Template::from_bytes("garbage", vec![7u8; 80]),
        );
        state.poll(&ctx);
        state.generate(CtrlParams::DEFAULT);
        assert!(state.generated.is_none());
        assert_eq!(
            state.gen_error.as_deref(),
            Some("no payload template is loaded")
        );
    }

    #[test]
    fn regenerating_after_the_template_goes_bad_clears_the_payload() {
        let ctx = egui::Context::default();
        let mut state = DeployState::with(
            Box::new(FakeBackend::new(Capabilities::ALL)),
            Template::from_bytes("ok", fake_template()),
        );
        state.poll(&ctx);
        state.generate(CtrlParams::DEFAULT);
        assert!(state.generated.is_some());
        assert!(state.gen_error.is_none());

        // Regenerating after the template went bad clears the payload
        // rather than leaving the previous image on screen.
        state.template = Template::from_bytes("bad", vec![1u8; 90]);
        state.poll(&ctx);
        state.generate(CtrlParams::DEFAULT);
        assert!(state.generated.is_none());
        assert_eq!(
            state.gen_error.as_deref(),
            Some("no payload template is loaded")
        );
    }

    #[test]
    fn deploy_without_a_payload_refuses() {
        let mut state = DeployState::with(
            Box::new(FakeBackend::new(Capabilities::ALL)),
            Template::from_bytes("ok", fake_template()),
        );
        state.deploy();
        assert_eq!(
            state.result,
            Some(Err(
                "nothing to deploy: generate the payload first".to_owned()
            ))
        );
    }

    #[test]
    fn events_drain_into_progress_notes_and_an_outcome() {
        let ctx = egui::Context::default();
        let outcome = DeployOutcome {
            version: Some(7),
            fingerprint: Some("0123456789abcdef".to_owned()),
            node_id: Some("00000000000000a1".to_owned()),
        };
        let backend = FakeBackend::scripted(
            Capabilities::ALL,
            vec![
                DeployEvent::Note("opening the port".to_owned()),
                DeployEvent::Progress {
                    done: 32,
                    total: 96,
                },
                DeployEvent::Progress {
                    done: 96,
                    total: 96,
                },
                DeployEvent::Done(outcome.clone()),
            ],
        );
        let mut state = DeployState::with(
            Box::new(backend),
            Template::from_bytes("ok", fake_template()),
        );
        state.poll(&ctx);

        // Nothing is delivered before a deploy starts.
        assert_eq!(state.progress, None);
        assert!(state.notes.is_empty());

        state.generate(CtrlParams::DEFAULT);
        state.deploy();
        assert!(state.in_flight);
        state.poll(&ctx);
        assert!(!state.in_flight);
        assert_eq!(state.progress, Some((96, 96)));
        assert_eq!(state.notes, vec!["opening the port".to_owned()]);
        assert_eq!(state.result, Some(Ok(outcome)));
    }

    #[test]
    fn a_failure_event_ends_the_deploy_with_its_text() {
        let ctx = egui::Context::default();
        let backend = FakeBackend::scripted(
            Capabilities::ALL,
            vec![
                DeployEvent::Progress {
                    done: 16,
                    total: 96,
                },
                DeployEvent::Failed("upload failed at step 3 (sys/payload/chunk)".to_owned()),
            ],
        );
        let mut state = DeployState::with(
            Box::new(backend),
            Template::from_bytes("ok", fake_template()),
        );
        state.poll(&ctx);
        state.generate(CtrlParams::DEFAULT);
        state.deploy();
        state.poll(&ctx);
        assert!(!state.in_flight);
        assert_eq!(
            state.result,
            Some(Err("upload failed at step 3 (sys/payload/chunk)".to_owned()))
        );
        // A second deploy clears the previous attempt's trail.
        state.deploy();
        assert_eq!(state.result, None);
        assert_eq!(state.progress, None);
        assert!(state.notes.is_empty());
    }

    /// The desktop build cannot deploy and says where deploying happens.
    #[test]
    fn the_native_backend_refuses_with_the_cli_instead() {
        let ctx = egui::Context::default();
        let mut state = DeployState::with(
            default_backend(),
            Template::from_bytes("ok", fake_template()),
        );
        assert_eq!(state.backend.capabilities(), Capabilities::NONE);
        state.poll(&ctx);
        state.generate(CtrlParams::DEFAULT);
        state.deploy();
        state.poll(&ctx);
        let Some(Err(text)) = &state.result else {
            panic!("the desktop backend must refuse: {:?}", state.result);
        };
        assert!(text.contains("aluda deploy"), "{text}");
        assert!(text.contains("Web Serial"), "{text}");
    }

    #[test]
    fn resolved_params_follow_the_model_and_the_scenario() {
        let mut state = AppState::default();
        // The reference model declares the §2.4 base set.
        assert_eq!(resolved_params(&state), CtrlParams::DEFAULT);

        // tc3_weak_motors overrides controller.wmax = 4.
        state.deploy.scenario = Some("tc3_weak_motors".to_owned());
        assert_eq!(
            resolved_params(&state),
            CtrlParams {
                wmax: 4.0,
                ..CtrlParams::DEFAULT
            }
        );
        // tc4_low_turn_gain overrides controller.kw = 1.
        state.deploy.scenario = Some("tc4_low_turn_gain".to_owned());
        assert_eq!(
            resolved_params(&state),
            CtrlParams {
                kw: 1.0,
                ..CtrlParams::DEFAULT
            }
        );
        // A scenario the model does not have resolves to the model's own
        // parameters rather than guessing.
        state.deploy.scenario = Some("no_such_scenario".to_owned());
        assert!(selected_scenario(&state).is_none());
        assert_eq!(resolved_params(&state), CtrlParams::DEFAULT);

        // Editing the model moves the numbers (the IR overlay).
        state.deploy.scenario = None;
        state.source = state
            .source
            .replace("name = \"kv\", value = 0.8", "name = \"kv\", value = 0.25");
        state.reparse();
        assert_eq!(
            resolved_params(&state),
            CtrlParams {
                kv: 0.25,
                ..CtrlParams::DEFAULT
            }
        );

        // A model that does not lower at all still resolves to the
        // reference base set, so the pane always shows something runnable.
        let broken = AppState::with_source("not toml at all".to_owned());
        assert!(broken.ir.is_none());
        assert_eq!(resolved_params(&broken), CtrlParams::DEFAULT);
    }
}
