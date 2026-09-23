# CLAUDE.md

## What this is

MIST: a PyQt5 + Vispy desktop app for manually segmenting individual trees out of LiDAR
point clouds (LAS/LAZ). Sources are imported into a project folder, loaded on demand,
cut with screen-space polygons, and saved as individuals (auto-save).

## Modules

- `main.py` — `MistApp`: wires signals to `TreeStore`/scene; owns `_selected`, `_redraw`
- `core/tree_store.py` — `TreeStore`: two point pools, view_state, unsaved edits
- `core/project_store.py` — the only code that reads/writes the project folder
- `core/las_io.py` — `save_las` (export)
- `core/format_utils.py` — display / Height Clip bar math
- `core/adjacency.py` — bbox-only neighbor search
- `core/object_table.py` — Advance table rows
- `core/cloud_distance.py` — C2C distance
- `core/text_match.py` — Advance name search
- `core/panel_metrics.py` — right-panel value column
- `core/picking.py` — nearest visible point to a click
- `ui/left_panel.py` — `LeftPanel`: buttons, emits signals only
- `ui/height_clip_bar.py` — `HeightClipBar` floated over the 3D view in Edit
- `ui/right_panel.py` — `RightPanel`: Project / Loaded groups, context menus
- `ui/project_tree.py`, `ui/loaded_tree.py` — the two panel tree views
- `ui/scene.py` — `PointCloudScene`: layers + LOD, pick modes, projection
- `ui/camera_fit.py` — view preset / Zoom to Fit / axis compass math
- `ui/axis_compass.py` — `AxisCompass`: XYZ axis overlay at the 3D view's bottom-right
- `ui/widgets.py` — shared widgets, icon loaders
- `ui/*_dialog.py`, `ui/select_pane.py` — modal dialogs

## Main flows

- Selection: `LeftPanel.sig_polygon_select` → `MistApp._on_start_polygon` →
  `PointCloudScene.start_polygon_selection` → `MistApp._on_polygon_selected` → `_redraw`.
  Hide: `_on_hide_selected` → `TreeStore.clip_by_indices_exclude`.
  Create Tree: `_on_create_tree` → `TreeStore.create_tree` → `TreeStore.save`.
- Height clip: `LeftPanel._begin_height_edit` → `MistApp._on_height_edit_toggled`.
  Drag → `_on_height_range_preview`; release → `_on_height_range_committed` → `_redraw_height_edit`.
  Apply: `LeftPanel._on_height_apply_clicked` → `MistApp._on_height_range_changed` →
  `TreeStore.set_height_range`. Cancel/Esc: `LeftPanel.cancel_height_edit`.
- Open/close: `_on_open_project` / `_on_new_project` → `_close_current_project` →
  `_open_project` → `TreeStore.open`. `_on_close_project` → `_close_current_project`.
- Load: `_on_source_load_requested` / `_on_tree_load_requested` → `_after_load_change`.

## Invariants

- A point is in exactly one pool: `loaded_sources` (unclassified) or `loaded_trees`.
  No in-memory assignment array.
- PoolKey is `("src", sid)` / `("tree", tid)`; indices are pool rows, not `local_id`.
- `visible_indices` = clip_mask ∧ eye ∧ height_range; `selectable_indices` = visible minus
  locked pools. Selection reads selectable. Change view_state only via `TreeStore` setters.
- Arrays in `xyz`, `clip_mask`, `_selected` are replaced, never mutated in place (`is` caches).
- Load/unload/create_tree/unassign clear the selection and `clip_history`.
- `loaded_bbox`, `visible_bbox`, `visible_xyz_bounds` answer different questions; don't swap them.
- Height Clip Edit exits only via `_end_height_edit` and never changes `height_range`.
- Height clip changes keep `_selected`. Hide / Create Tree stop and offer a height reset while
  selected points are outside it. Invert ignores the height clip.
- Colors, eye and lock are not saved.
- On disk (`docs/data_structure_v3.md`) only `project.json` is ever replaced; the commit is
  `project_store.commit_catalog`. Only `json_version: 3` opens. Dirty trees can't be unloaded.
- Draw only via `set_layer` + `commit_layers`. Project via `screen_projection_matrix`
  checked by `verify_projection_matrix`; never hand-roll MVP math.

## Development rules

- No git operations (commit, push, branch, ...) unless explicitly asked.
- Run: `python main.py [project_folder]`
- Test: `.venv/Scripts/python.exe -m pytest tests/ -q`
- Refer to code by name, never line number. Design history goes in `docs/`, not here.
