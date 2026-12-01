//! The editor's panes and their `egui_tiles` layout.
//!
//! Layout: left ModelTree (tabbed with Scenarios), center Editor, right
//! Scope, bottom Issues. Each pane is a plain function over
//! [`AppState`](crate::state::AppState) so the egui_kittest tests exercise
//! exactly the production UI code.

pub mod editor;
pub mod issues;
pub mod model_tree;
pub mod scenarios;
pub mod scope;

use eframe::egui;

use crate::state::AppState;

/// The panes of the editor shell.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Pane {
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
}

/// `egui_tiles` behavior dispatching each pane to its module.
pub struct PaneBehavior<'a> {
    pub state: &'a mut AppState,
}

impl egui_tiles::Behavior<Pane> for PaneBehavior<'_> {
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
            Pane::ModelTree => model_tree::ui(self.state, ui),
            Pane::Editor => editor::ui(self.state, ui),
            Pane::Scope => scope::ui(self.state, ui),
            Pane::Scenarios => scenarios::ui(self.state, ui),
            Pane::Issues => issues::ui(self.state, ui),
        }
        egui_tiles::UiResponse::None
    }
}

/// Default layout: left ModelTree (tabbed with Scenarios), center Editor,
/// right Scope, bottom Issues.
pub fn default_tree() -> egui_tiles::Tree<Pane> {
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
