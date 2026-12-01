//! Thin entry point for the aluda editor; everything real lives in the
//! `aluda_app` library crate (so the UI tests can drive it).

use aluda_app::AludaApp;

/// Native: an optional CLI argument names a model TOML file to open
/// instead of the embedded reference robot model.
#[cfg(not(target_arch = "wasm32"))]
fn main() -> eframe::Result {
    let app = match std::env::args().nth(1) {
        Some(path) => match std::fs::read_to_string(&path) {
            Ok(source) => AludaApp::with_source(source),
            Err(e) => {
                eprintln!(
                    "aluda: cannot read `{path}`: {e}; opening the built-in robot model"
                );
                AludaApp::default()
            }
        },
        None => AludaApp::default(),
    };
    eframe::run_native(
        "aluda",
        eframe::NativeOptions::default(),
        Box::new(move |_cc| Ok(Box::new(app))),
    )
}

/// wasm32: attach to the `aluda_canvas` element created by `index.html`.
#[cfg(target_arch = "wasm32")]
#[allow(clippy::expect_used)] // Startup-only: a missing canvas is unrecoverable.
fn main() {
    use eframe::wasm_bindgen::JsCast as _;

    let web_options = eframe::WebOptions::default();
    wasm_bindgen_futures::spawn_local(async move {
        let document = web_sys::window()
            .and_then(|w| w.document())
            .expect("no document");
        let canvas = document
            .get_element_by_id("aluda_canvas")
            .expect("index.html must have a canvas with id aluda_canvas")
            .dyn_into::<web_sys::HtmlCanvasElement>()
            .expect("aluda_canvas is not a canvas element");
        eframe::WebRunner::new()
            .start(
                canvas,
                web_options,
                Box::new(|_cc| Ok(Box::new(AludaApp::default()))),
            )
            .await
            .expect("failed to start eframe web runner");
    });
}
