//! aluda editor shell — M4 seed.
//!
//! A minimal eframe/egui app with an `egui_tiles` layout: model tree on
//! the left (tabbed with scenarios), editor in the center, scope on the
//! right, issues along the bottom. Every pane is a placeholder; real
//! content arrives in M4. Compiles natively and for wasm32 (trunk build).

use eframe::egui;

/// The panes of the editor shell.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Pane {
    ModelTree,
    Editor,
    Scope,
    Scenarios,
    Issues,
}

impl Pane {
    fn title(self) -> &'static str {
        match self {
            Pane::ModelTree => "Model",
            Pane::Editor => "Editor",
            Pane::Scope => "Scope",
            Pane::Scenarios => "Scenarios",
            Pane::Issues => "Issues",
        }
    }

    fn placeholder(self) -> &'static str {
        match self {
            Pane::ModelTree => "Model tree (M4): blocks and connections of the open model.",
            Pane::Editor => "Editor (M4): block diagram / TOML source of the open model.",
            Pane::Scope => "Scope (M4): recorded signals plotted per scenario run.",
            Pane::Scenarios => "Scenarios (M4): reference scenarios, run buttons, overrides.",
            Pane::Issues => "Issues (M4): parse diagnostics with spans, click-to-jump.",
        }
    }
}

struct AppState {
    tree: egui_tiles::Tree<Pane>,
}

impl AppState {
    fn new() -> Self {
        Self {
            tree: default_tree(),
        }
    }
}

/// Default layout: left ModelTree (tabbed with Scenarios), center Editor,
/// right Scope, bottom Issues.
fn default_tree() -> egui_tiles::Tree<Pane> {
    let mut tiles = egui_tiles::Tiles::default();

    let model_tree = tiles.insert_pane(Pane::ModelTree);
    let scenarios = tiles.insert_pane(Pane::Scenarios);
    let left = tiles.insert_tab_tile(vec![model_tree, scenarios]);
    let editor = tiles.insert_pane(Pane::Editor);
    let scope = tiles.insert_pane(Pane::Scope);

    let mut row = egui_tiles::Linear::new(
        egui_tiles::LinearDir::Horizontal,
        vec![left, editor, scope],
    );
    row.shares.set_share(left, 0.22);
    row.shares.set_share(editor, 0.48);
    row.shares.set_share(scope, 0.30);
    let row = tiles.insert_container(row);

    let issues = tiles.insert_pane(Pane::Issues);
    let mut column = egui_tiles::Linear::new(egui_tiles::LinearDir::Vertical, vec![row, issues]);
    column.shares.set_share(row, 0.78);
    column.shares.set_share(issues, 0.22);
    let root = tiles.insert_container(column);

    egui_tiles::Tree::new(egui::Id::unique("aluda_layout"), root, tiles)
}

struct ShellBehavior;

impl egui_tiles::Behavior<Pane> for ShellBehavior {
    fn tab_title_for_pane(&mut self, pane: &Pane) -> egui::WidgetText {
        pane.title().into()
    }

    fn pane_ui(
        &mut self,
        ui: &mut egui::Ui,
        _tile_id: egui_tiles::TileId,
        pane: &mut Pane,
    ) -> egui_tiles::UiResponse {
        match pane {
            Pane::Scope => {
                // Empty plot as the scope placeholder, so the pane already
                // has the widget real signals will land in.
                egui_plot::Plot::new("scope_plot")
                    .allow_drag(false)
                    .show(ui, |_plot_ui| {});
            }
            _ => {
                ui.centered_and_justified(|ui| {
                    ui.label(pane.placeholder());
                });
            }
        }
        egui_tiles::UiResponse::None
    }
}

struct AludaApp {
    state: AppState,
}

impl AludaApp {
    fn new(_cc: &eframe::CreationContext<'_>) -> Self {
        Self {
            state: AppState::new(),
        }
    }
}

impl eframe::App for AludaApp {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.state.tree.ui(&mut ShellBehavior, ui);
    }
}

#[cfg(not(target_arch = "wasm32"))]
fn main() -> eframe::Result {
    let native_options = eframe::NativeOptions::default();
    eframe::run_native(
        "aluda",
        native_options,
        Box::new(|cc| Ok(Box::new(AludaApp::new(cc)))),
    )
}

#[cfg(target_arch = "wasm32")]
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
                Box::new(|cc| Ok(Box::new(AludaApp::new(cc)))),
            )
            .await
            .expect("failed to start eframe web runner");
    });
}
