# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MIST (Manual Individual tree Segmentation Tool) — a PyQt5 + Vispy desktop app for manually
segmenting individual trees out of LiDAR point clouds (LAS/LAZ files).

## Running

```
python main.py [optional_project_folder_path]
```

If a folder path is passed, it is opened as a project automatically on startup (calls
`_open_project` after the window is shown). Otherwise use the "プロジェクトを開く" button to
pick or create a project folder, then "LASをインポート" to add `.las`/`.laz` source files to it.

Dependencies (no requirements.txt present — installed in `.venv`): `PyQt5`, `vispy`, `numpy`,
`laspy`. There is no test suite, lint config, or build step in this repo.

## Architecture

```
main.py     - MistApp (QMainWindow): wires UI signals to TreeStore operations, owns the
              point-in-polygon selection logic and orchestrates scene refreshes.
core/
  las_io.py     - load_las: reads a single .las/.laz into (xyz ndarray, attrs dict)
                  save_las: writes an xyz-only (N,3) array to a LAS file
  project_io.py - load_project_meta / save_project_meta / load_source_xyz / save_source_xyz:
                  reads and writes a project folder (project.json + sources/<id>.npz)
  tree_store.py - TreeStore: holds point cloud data, per-point tree assignment, and
                  visibility/clip state
ui/
  left_panel.py - LeftPanel: left sidebar (open project, import LAS, polygon/clip/create-tree/
             center-pick buttons, height clip group), communicates upward only via pyqtSignal
  right_panel.py - RightPanel: right sidebar (source-file checkboxes, individual checkboxes,
             export button); source/individual lists sit in a QSplitter for resizable vertical
             allocation, communicates upward only via pyqtSignal
  widgets.py - shared UI helpers (_ColorSwatch, _show_palette_popup, _make_list_row,
             _clear_layout, _make_separator) used by both side panels
  scene.py - PointCloudScene: Vispy SceneCanvas wrapper, polygon-selection & camera-center-pick
             mouse handling, world-to-screen projection, rotation-pivot marker
```

### Project persistence

A project folder holds `project.json` (`{"sources": {"1": "a.las", "2": "b.las"}, "tree_names":
{"1": "tree_001"}}`, mapping `source_id -> original filename` and `tree_id -> 個体名`),
`sources/<source_id>.npz` (each holding the source's `xyz` array under the key `xyz`), and
`trees/<source_id>.npz` (each holding that source's `tree_assignments` array under the key
`tree_assignments`, written only on explicit save). `core/project_io.py` is the only module that
reads/writes this layout.

- "プロジェクトを開く" → `MistApp._on_open_project` picks/creates a folder and calls
  `_open_project(folder)`: rebuilds `TreeStore` from scratch, loading each source's `xyz` from
  `sources/<id>.npz` in `source_id` order (so `TreeStore.add_source` reassigns the same ids), then
  `TreeStore.load_segmentation(tree_names, tree_assignments)` restores `tree_names`,
  `tree_assignments`, and `tree_colors` (recomputed deterministically from `tree_id` via
  `PALETTE_COLORS`, not stored). `view_state` (visibility/clip state) is **not** persisted — every
  project open starts with everything visible and an empty clip history.
- "LASをインポート" → `MistApp._on_import_las` requires `self.project_folder` to be set (warns
  otherwise), reads selected `.las`/`.laz` via `load_las`, calls `TreeStore.add_source` to get a
  new `source_id`, writes `sources/<id>.npz` via `project_io.save_source_xyz`, and rewrites
  `project.json` via `project_io.save_project_meta`.
- "プロジェクトを保存" → `MistApp._on_save_project` writes `tree_names` to `project.json` via
  `project_io.save_project_meta` and each source's `tree_assignments` to `trees/<id>.npz` via
  `project_io.save_tree_assignments`. This is the only way segmentation results are persisted.

### Data model

- `TreeStore.sources: dict[str, np.ndarray]` — per-LAS-file `(N,3)` xyz arrays, the immutable
  "raw material". Keyed by filename (e.g. `"a.las"`).
- `TreeStore.tree_assignments: dict[str, np.ndarray]` — per-source `int32` array, same length as
  `sources[name]`. `0` = unclassified, `n` = belongs to individual `n`. This is the single
  source of truth for individual assignment; there is no nested `trees[name][source]=indices`
  structure.
- `TreeStore.tree_names: dict[int, str]` — `tree_id -> 個体名` (user-supplied at creation time).
- `TreeStore.view_state["tree_visible"]: dict[int, bool]` — per-individual show/hide, toggled
  from the "個体一覧" checkboxes in the right panel.
- `TreeStore.view_state["source_visible"]: dict[str, bool]` — per-source-file show/hide,
  toggled from the "ソースファイル" checkboxes in the right panel. Only affects unclassified
  points from that source (does not hide that source's already-segmented individual points).
- `TreeStore.view_state["height_range"]: tuple[float, float] | None` — visible Z range
  `[z_min, z_max]` (inclusive), or `None` for no height filtering. Independent of
  `clip_indices`/`tree_visible`/`source_visible`; applied as an additional AND condition in
  `_update_visible_indices`. Not part of `clip_history` (not undoable, same as
  `tree_visible`/`source_visible`).
- `TreeStore.view_state["clip_indices"]: dict[str, np.ndarray]` — indices into `sources[name]`
  that have **not been manually hidden**, regardless of classification (unclassified or
  belonging to an individual). `clip_by_indices_exclude` removes indices from here without
  touching `tree_assignments` — "hide selection" works the same whether the selection is unclassified
  or already part of an individual.
- `TreeStore.view_state["clip_history"]: deque(maxlen=20)` — snapshots of `clip_indices` for
  Undo, pushed by `clip_by_indices_exclude`. `create_tree()` clears this deque (you cannot Undo
  past an individual-creation point — kept simple deliberately).
- `TreeStore.view_state["visible_indices"]: dict[str, np.ndarray]` — the actual "currently
  shown/selectable" point set. `_update_visible_indices()` recomputes and caches this from
  `clip_indices` filtered by `source_visible` (for unclassified points, `tree_assignments == 0`) and
  `tree_visible` (for points belonging to a visible individual, `tree_assignments == tree_id`). Since
  `tree_assignments[i]` is either `0` or exactly one `tree_id`, a point can never appear in both
  buckets — no dedup needed. This recompute runs at the end of every mutator
  (`add_source`, `set_source_visible`, `set_tree_visible`, `clip_by_indices_exclude`,
  `undo_clip`, `reset_clip`, `create_tree`) — the view layer just reads `visible_indices`
  directly, no read-time computation.

### Selection flow (polygon clip)

This is the core interaction and spans all three layers — read all of them together when
touching selection logic:

1. `LeftPanel` emits `sig_polygon_select` → `MistApp._on_start_polygon` →
   `PointCloudScene.start_polygon_selection()` (disables camera interaction, enters polygon mode).
2. `PointCloudScene` collects screen-space vertices on left-click, draws a yellow guide line,
   and on right-click (≥3 points) calls `on_polygon_selected(screen_pts)`.
3. `MistApp._on_polygon_selected`:
   - Reads `TreeStore.view_state["visible_indices"]` to get the current candidate point set
     (unclassified points from visible sources + points belonging to visible individuals).
   - Projects each source's candidate xyz to screen space via `PointCloudScene.world_to_screen`
     (uses Vispy's actual `node_transform`, not a hand-rolled MVP matrix — this was a deliberate
     fix for selection drift caused by camera angle/FOV math).
   - Runs `_points_in_polygon` (ray casting) in screen space and accumulates hits into
     `self._selected` via `np.union1d` (so multiple polygons add to the selection instead of
     replacing it).
   - Calls `MistApp._redraw_with_selection(candidates)` to re-render.
4. "選択範囲を非表示" → `TreeStore.clip_by_indices_exclude` removes selected indices from
   `clip_indices` (snapshotting prior state for Undo, then recomputing `visible_indices`) →
   `_refresh_scene()`. `tree_assignments` is never touched by this, so hiding part of an
   already-segmented individual just hides those points without losing their assignment.
5. Undo/Reset map to `TreeStore.undo_clip()` / `TreeStore.reset_clip()`.

### Individual (tree) creation flow

- "個体を作成" button → `MistApp._on_create_tree`: prompts for a name via `QInputDialog`
  (defaulting to `tree_{NNN}`), then calls `TreeStore.create_tree(name, self._selected)`.
- `TreeStore.create_tree`: assigns `tree_id = len(tree_names) + 1`, sets
  `tree_assignments[src][idx] = tree_id` for every selected point, registers `tree_names[tree_id]` and
  `view_state["tree_visible"][tree_id] = True`, clears `clip_history`, and calls
  `_update_visible_indices()`.
  `clip_indices` is untouched — the recompute reclassifies these points from "unclassified" to
  "belongs to individual `tree_id`" in `visible_indices`.
- Re-selecting points that already belong to an individual and creating another individual
  overwrites their `tree_assignments` entry (last write wins) — this is the intended behavior for
  re-segmenting.
- `RightPanel.update_tree_list(tree_names)` rebuilds the "個体一覧" checkbox list
  (`sig_tree_visibility(tree_id, visible)`); `MistApp._on_tree_visibility` calls
  `TreeStore.set_tree_visible(tree_id, visible)` (updates `view_state["tree_visible"]` and recomputes
  `visible_indices`), resets `self._selected`, and refreshes the scene.

### Height clip

The "高さクリップ" group in the side panel has Z min/Z max `QSlider`s (each with a label
showing the current value, internally scaled to integers via `HEIGHT_SLIDER_SCALE=100`) plus
"適用" (apply) and "解除" (reset) buttons. The two sliders clamp each other — moving the min
slider above the max slider's value (or vice versa) drags the other slider along to keep
min <= max.

- After project open/import, `MistApp` calls `LeftPanel.set_height_bounds(z_min, z_max)` with
  the combined Z range of all loaded sources, which stores `self._z_bounds = (z_min, z_max)`,
  sets each slider's range to the full data range, sets both sliders to that full range, and
  updates the value labels (does not emit `sig_height_range_changed`).
- "適用" → `sig_height_range_changed(z_min, z_max)` → `MistApp._on_height_range_changed` →
  `TreeStore.set_height_range((z_min, z_max))`, then clears `self._selected` and redraws.
- "解除" → `LeftPanel._on_height_reset_clicked` emits `sig_height_range_reset` →
  `MistApp._on_height_range_reset` → `TreeStore.set_height_range(None)`, then clears
  `self._selected` and redraws; it also calls `set_height_bounds(*self._z_bounds)` to reset
  both sliders back to the full data range.
- Since `_update_visible_indices` applies `height_range` to `visible_indices`, polygon
  selection, individual creation, and other `visible_indices`-driven features automatically
  respect the height clip with no extra wiring.

### Export

"個体出力" button (in `RightPanel`) → `sig_export_trees` → `MistApp._on_export_trees`:

- If `TreeStore.tree_names` is empty, warns and returns.
- Otherwise prompts for an output folder via `QFileDialog.getExistingDirectory`.
- For each `(tree_id, name)` in `tree_names`, gathers that individual's points across all
  sources (`tree_assignments[source_id] == tree_id`) — this is the full assignment, independent
  of current `clip_indices`/`tree_visible`/`source_visible`/`height_range` — and writes them via
  `core.las_io.save_las(folder / f"{name}.las", xyz)`. Individuals with no points are skipped.
- Output LAS files contain only xyz (no intensity/other attributes, matching what `TreeStore`
  retains); filenames are the individual name as-is (no sanitization).

### Scene layer convention

`MistApp._redraw_with_selection(candidates)` is the single place that turns
`view_state["visible_indices"]` + `self._selected` into Vispy `Markers` layers, tracked in
`PointCloudScene._markers` by string id:
- `src:<filename>` — unclassified, non-selected points for a source (`SOURCE_COLOR`)
- `tree:<tree_id>` — non-selected points belonging to individual `tree_id`, combined across
  all source files (color from `TREE_COLORS`, indexed by `tree_id`)
- `sel` — all currently-selected points, combined into a single layer regardless of source or
  classification (`SELECTED_COLOR`)

`clear_all_layers()` / `set_layer()` are the only ways layers should be manipulated; don't reach
into `_markers` directly from `main.py`. The rotation-pivot marker (`_center_marker`) is a
separate Vispy `Markers` instance, not part of `_markers`.

### Camera

`ui/scene.py` defines `_PanRightCamera(scene.cameras.TurntableCamera)` which remaps right-drag
to panning (computed manually from azimuth/elevation) while left-drag remains the default
turntable rotation. Left-click/right-click are also overloaded for polygon-selection vertex
add/confirm when in polygon mode — `view.camera.interactive` is toggled to avoid conflicts.

"回転中心を設定" button → `start_center_pick_mode()`: the next left-click finds the nearest
selectable point (`TreeStore.view_state["visible_indices"]`, within `CENTER_PICK_RADIUS_PX`)
and calls `set_camera_center()`. While the camera is being rotated/panned/zoomed, a small yellow
pivot marker is shown at `view.camera.center` (CloudCompare-style); it's hidden again during
polygon/center-pick mode or once the camera is idle (via a `Timer` on wheel events).
