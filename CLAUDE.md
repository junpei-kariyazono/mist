# CLAUDE.md

> **注意**: このファイルは「点群の遅延ロード化」アップデートの作業中の状態を
> 記述している。データモデルと永続化に関する記述（特に "Project persistence",
> "Data model", "Remain classification"）は古い可能性がある。
> **あるべき仕様は必ず `docs/data_structure.md` を見ること。**
> 本ファイルは「現状のコードがどうなっているか」を知る目的にのみ使う。

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MIST (Manual Individual tree Segmentation Tool) — a PyQt5 + Vispy desktop app for manually
segmenting individual trees out of LiDAR point clouds (LAS/LAZ files).

## Running

```
python main.py [optional_project_folder_path]
```

If a folder path is passed, it is opened as a project automatically on startup (calls
`_open_project` after the window is shown). Otherwise use the "Open Project" button to
pick or create a project folder, then "Import LAS" to add `.las`/`.laz` source files to it.

Dependencies are pinned in `requirements.txt` (`PyQt5`, `vispy`, `numpy`, `laspy`) and
installed in `.venv`. There is no test suite, lint config, or build step in this repo.

## Architecture

```
main.py     - MistApp (QMainWindow): wires UI signals to TreeStore operations, owns the
              point-in-polygon selection logic and orchestrates scene refreshes.
core/
  las_io.py     - load_las: reads a single .las/.laz into an xyz-only (N,3) ndarray (non-XYZ
                  attributes are not read) in CHUNK_SIZE=500_000-point chunks, calling an optional
                  on_progress(done, total) callback after each chunk (drives the import dialog)
                  save_las: writes an xyz-only (N,3) array to a LAS file
  project_io.py - load_project_meta / save_project_meta / load_source_xyz / save_source_xyz:
                  reads and writes a project folder (project.json + sources/<id>.npz)
  tree_store.py - TreeStore: holds point cloud data, per-point tree assignment, and
                  visibility/clip state
ui/
  left_panel.py - LeftPanel: left sidebar. Buttons outside the "Selection & Clip" group are
             QPushButton with icon-left (Open Project / Save Project / Import LAS / Export LAS,
             plus a "ビュー操作" group with the "Set Center" pivot button — it relabels to
             "Set Pivot" once reset — and an "Identify Point" button below it, see
             "所属確認 (Identify)"). "Export LAS" opens `ExportSelectionDialog` via
             `sig_export_las` → `MistApp._on_export_points` (see "Export").
             "Selection & Clip" group uses QToolButton (icon-above, label-below, 54 px tall, 2-column
             layout with QSizePolicy.Ignored for equal widths): Start / Deselect, Hide / Invert,
             Undo / Reset, Create Tree. "Hide" emits sig_hide_selected (hide the selected points)
             and "Invert" emits sig_invert_selection (invert the current selection); "keep only the
             selection" is done as Invert→Hide. Module-level _svg_icon() / _png_icon() helpers
             load Tabler SVG and custom PNG assets respectively. Communicates upward only via pyqtSignal.
  right_panel.py - RightPanel: right sidebar; source-file and individual lists (each row has
             a _LockToggle lock button, an _EyeToggle visibility button, a _ColorSwatch color
             picker, and a name — source rows also show their unclassified-point percentage);
             each list's header also has its own _EyeToggle to show/hide everything in that list
             at once (see "Color customization"); a third "Remain" section (see "Remain
             classification") sits at the same QSplitter level with a single show/hide _EyeToggle
             and read-only per-source remain-count rows (no lock/swatch/rename); right-clicking a source
             row opens a QMenu to transfer its unclassified points to remain; the three sections
             sit in a QSplitter for resizable vertical allocation, communicates upward only via
             pyqtSignal. The LAS export button lives in `LeftPanel`, not here (see "Export").
  widgets.py - shared UI helpers (_ColorSwatch, _show_palette_popup, _EyeToggle, _LockToggle,
             _load_icon, _load_svg_icon, _make_list_row, _clear_layout, _make_separator,
             _ClickableLabel, _ClickableRow, _InlineEditLabel) used by both side panels.
             _load_svg_icon uses QSvgRenderer + CompositionMode_SourceIn to colorize Tabler SVG assets.
             _ClickableRow is the QWidget each list row is built on (`_make_list_row`); clicking
             empty space in the row (outside the lock/eye/swatch/label children, which consume
             their own clicks) also fires the row's `clicked` signal, used for highlighting.
  export_dialog.py - ExportSelectionDialog: modal dialog (shown from LeftPanel's "Export LAS"
             button) listing every source and individual with checkboxes + color swatches
             and "全選択"/"全解除" buttons; returns the selected source_ids/tree_ids
  scene.py - PointCloudScene: Vispy SceneCanvas wrapper, polygon-selection & camera-center-pick
             mouse handling, world-to-screen projection, rotation-pivot gizmo, and the
             height-clip preview planes. set_layer caches each layer's (xyz, color, size) and
             skips re-uploading identical data.
```

### Project persistence

A project folder holds `project.json` (`{"sources": {"1": "a.las", "2": "b.las"}, "tree_names":
{"1": "tree_001"}}`, mapping `source_id -> original filename` and `tree_id -> 個体名`),
`sources/<source_id>.npz` (each holding the source's `xyz` array under the key `xyz`), and
`trees/<source_id>.npz` (each holding that source's `tree_assignments` array under the key
`tree_assignments`, written only on explicit save). **Colors are not persisted** — every source/
individual is colored from `PALETTE_COLORS` by id order each time the project is opened (older
`project.json` files that still contain `source_colors`/`tree_colors` keys are simply ignored).
`core/project_io.py` is the only module that reads/writes this layout.

- "Open Project" → `MistApp._on_open_project` picks/creates a folder and calls
  `_open_project(folder)`: rebuilds `TreeStore` from scratch, loading each source's `xyz` from
  `sources/<id>.npz` in `source_id` order (so `TreeStore.add_source` reassigns the same ids,
  including `source_colors` from `PALETTE_COLORS`), then
  `TreeStore.load_segmentation(tree_names, tree_assignments)` restores `tree_names`,
  `tree_assignments`, and assigns `tree_colors` from `PALETTE_COLORS` by `tree_id`.
  `view_state` (visibility/clip state) is **not** persisted — every project open starts with
  everything visible and an empty clip history.
- "Import LAS" → `MistApp._on_import_las` requires `self.project_folder` to be set (warns
  otherwise), reads selected `.las`/`.laz` via `load_las`, calls `TreeStore.add_source` to get a
  new `source_id`, writes `sources/<id>.npz` via `project_io.save_source_xyz`, and rewrites
  `project.json` via `project_io.save_project_meta`.
- "Save Project" → `MistApp._on_save_project` writes `tree_names` to `project.json` via
  `project_io.save_project_meta` and each source's `tree_assignments` to `trees/<id>.npz` via
  `project_io.save_tree_assignments`. This is the only way segmentation results are persisted
  (colors are never saved). Tree name renames are additionally auto-saved immediately via
  `MistApp._on_tree_renamed`.

### Data model

All of `sources`, `source_names`, `tree_assignments`, `source_colors`, and the `view_state`
dicts below are keyed by the **integer `source_id`** that `TreeStore.add_source` assigns
(1, 2, 3, ... in the order sources were added/loaded) — not by filename. The string-keyed
`{"1": "a.las", ...}` shown in the Project persistence section is just `project.json`'s JSON
serialization (JSON object keys must be strings); in memory these are `int` keys.

- `TreeStore.sources: dict[int, np.ndarray]` — `source_id -> (N,3)` xyz array, the immutable
  "raw material" for that source.
- `TreeStore.source_names: dict[int, str]` — `source_id -> original filename` (e.g. `"a.las"`),
  used for display and as the export filename stem for unclassified points.
- `TreeStore.tree_assignments: dict[int, np.ndarray]` — `source_id -> int32` array, same length
  as `sources[source_id]`. `0` = unclassified, `REMAIN_ID` (`-1`) = remain (intentionally
  discarded noise/floating points — see "Remain classification" below), `n` (>0) = belongs to
  individual `n`. This is the single source of truth
  for individual assignment; there is no nested `trees[source][indices]` structure.
- `TreeStore.tree_names: dict[int, str]` — `tree_id -> 個体名` (user-supplied at creation time).
- `TreeStore.source_colors: dict[int, list[float]]` / `TreeStore.tree_colors: dict[int,
  list[float]]` — RGB color (0-1 floats) per source/individual, assigned from `PALETTE_COLORS`
  by id order on `add_source`/`create_tree` and overridable via `set_source_color`/`set_tree_color`
  (see "Color customization" below). **Not persisted** — reassigned from `PALETTE_COLORS` on every
  project open.
- `TreeStore.view_state["visible_indices"]: dict[int, np.ndarray]` — **primary output** (what
  the view reads). `_update_visible_indices()` recomputes and caches this from `clip_indices`
  filtered by `source_visible` (for unclassified points, `tree_assignments == 0`), `tree_visible`
  (for points belonging to a visible individual, `tree_assignments == tree_id`),
  and `remain_visible` (for `tree_assignments == REMAIN_ID`), further AND-ed with `height_range` if
  set. Since `tree_assignments[i]` is exactly one of `0`/`REMAIN_ID`/a single
  `tree_id`, a point can never appear in more than one bucket — no dedup needed. This recompute
  runs at the end of every mutator (`add_source`, `set_source_visible`, `set_tree_visible`,
  `set_remain_visible`,
  `set_source_locked`, `set_tree_locked`, `set_height_range`, `clip_by_indices_exclude`,
  `undo_clip`, `reset_clip`, `create_tree`,
  `transfer_unclassified_to_remain`, `revert_remain_to_unclassified`) — the
  view layer just reads `visible_indices` directly, no read-time computation.
- `TreeStore.view_state["clip_indices"]: dict[int, np.ndarray]` — feeds `visible_indices`.
  Indices into `sources[source_id]` that have **not been manually hidden**, regardless of
  classification (unclassified or belonging to an individual). `clip_by_indices_exclude` (the
  "Hide" operation) removes the selected indices from this dict without touching
  `tree_assignments` — hiding works the same whether the selection is unclassified or already
  part of an individual. (There is no "include"/keep-outside primitive — "keep only the
  selection" is achieved as Invert→Hide in the UI.)
- `TreeStore.view_state["clip_history"]: deque(maxlen=20)` — feeds `visible_indices` (Undo).
  **Deltas, not snapshots**: each entry is `{source_id: removed_indices}` (only the indices that
  Hide actually removed from `clip_indices`), pushed by `clip_by_indices_exclude` — so history
  memory scales with selection size, not source size. `undo_clip` re-adds the popped delta.
  `create_tree()` clears this deque (you cannot Undo past an individual-creation point — kept
  simple deliberately).
- `TreeStore.view_state["source_visible"]: dict[int, bool]` — feeds `visible_indices`.
  Per-source show/hide, toggled from the "ソースファイル" rows in the right panel. Only affects
  unclassified points from that source (does not hide that source's already-segmented individual
  points).
- `TreeStore.view_state["tree_visible"]: dict[int, bool]` — feeds `visible_indices`.
  Per-individual show/hide, toggled from the "個体一覧" rows in the right panel.
- `TreeStore.view_state["remain_visible"]: bool` — feeds `visible_indices`. A single flag (not
  per-id, unlike `source_visible`/`tree_visible`) toggled from the "Remain" `_EyeToggle` in the
  "Remain" section — shows/hides every `REMAIN_ID` (remain) point across all sources at
  once. There is no `remain_locked` counterpart: remain points stay in `selectable_indices`
  whenever visible, so re-selecting and using "Create Tree" is the way to "undo" a transfer.
- `TreeStore.view_state["height_range"]: tuple[float, float] | None` — feeds `visible_indices`.
  Visible Z range `[z_min, z_max]` (inclusive), or `None` for no height filtering. Independent of
  `clip_indices`/`tree_visible`/`source_visible`; applied as an additional AND condition in
  `_update_visible_indices`. Not part of `clip_history` (not undoable).
- `TreeStore.view_state["selectable_indices"]: dict[int, np.ndarray]` — **secondary output**
  (what polygon selection reads). `visible_indices` further filtered to drop points from a locked
  source (`source_locked`, unclassified points only) or a locked individual (`tree_locked`).
  Recomputed alongside `visible_indices` in the same `_update_visible_indices()` pass.
- `TreeStore.view_state["source_locked"]: dict[int, bool]` — feeds `selectable_indices`.
  Per-source lock flag, toggled via the `_LockToggle` button. Only affects unclassified points,
  mirroring `source_visible`. Initialized to `False` — never persisted. Because a locked source's
  unclassified points are dropped from `selectable_indices` they can never enter the selection,
  so the "Hide" operation (`clip_by_indices_exclude`, which only subtracts selected indices) can
  never hide them — locking thus protects them from being hidden, with no special-case code.
- `TreeStore.view_state["tree_locked"]: dict[int, bool]` — feeds `selectable_indices`.
  Per-individual lock flag. Locking does not affect `visible_indices` (the point stays rendered);
  it only removes the point from `selectable_indices`. Initialized to `False` — never persisted.
  Same automatic protection as `source_locked`: unselectable ⇒ never subtracted by "Hide".
- `TreeStore.unclassified_percent() -> dict[int, float]` — `source_id -> %` of that source's
  points with `tree_assignments == 0`, shown next to each source row in `RightPanel`.

### Selection flow (polygon clip)

This is the core interaction and spans all three layers — read all of them together when
touching selection logic:

1. `LeftPanel` emits `sig_polygon_select` → `MistApp._on_start_polygon` →
   `PointCloudScene.start_polygon_selection()` (disables camera interaction, enters polygon mode).
2. `PointCloudScene` collects screen-space vertices on left-click, draws a yellow guide line,
   and on right-click (≥3 points) calls `on_polygon_selected(screen_pts)`.
3. `MistApp._on_polygon_selected`:
   - Reads `TreeStore.view_state["selectable_indices"]` to get the current candidate point set
     (unclassified points from visible, unlocked sources + points belonging to visible, unlocked
     individuals).
   - Fetches the composed scene→canvas homogeneous matrix once via
     `PointCloudScene.screen_projection_matrix()` and validates it against Vispy's actual chain
     transform on a ≤1024-point sample (`verify_projection_matrix`); on mismatch it falls back to
     the per-source `world_to_screen` path. (Never hand-roll MVP math here — a hand-rolled matrix
     once caused selection drift; the sample check exists to keep the single-matmul fast path
     honest against Vispy.)
   - Runs `_select_in_polygon` (module-level helper in `main.py`): chunked (2M-point) gather +
     single matmul projection, drops behind-camera points (`w <= 0`), prefilters by the polygon's
     screen bbox, then ray-casts (`_points_in_polygon`) only the bbox survivors.
   - Accumulates hits into `self._selected` — a **per-source bool mask** of full source length
     (`mask[indices[inside]] = True`), so multiple polygons add to the selection with no sorting.
     Invariant: only masks with ≥1 True are stored, so `if not self._selected:` means "no
     selection". `_selected_as_indices()` converts masks to index arrays at the TreeStore API
     boundary (Hide, Create Tree); `_selection_count()` sums mask bits for status text.
   - Calls `MistApp._redraw()` to re-render.
4. "Hide" → `MistApp._on_hide_selected` → `TreeStore.clip_by_indices_exclude`
   removes the selected indices from `clip_indices` via a scatter mask (no sorting; pushes only
   the **removed-index delta** onto `clip_history` for Undo, then recomputes `visible_indices`)
   → `_redraw()`.
   `tree_assignments` is never touched by this, so hiding part of an already-segmented
   individual just hides those points without losing their assignment. Because locked
   sources/individuals are excluded from `selectable_indices`, their points can never be in the
   selection and so are never subtracted here — locking protects them from Hide automatically,
   with no special-case code. This is the **only** clip primitive (there is no keep-outside
   operation).
5. "Invert" → `MistApp._on_invert_selection` rebuilds `self._selected` as
   `selectable_indices` minus the current selection (per source, as mask ops:
   scatter `selectable` into a fresh mask then `&= ~old`), so locked/hidden/
   already-selected points are excluded from the result. It does not touch `clip_indices` (it
   only changes which points are selected) → `_redraw()`. "Keep only the selection" (the old
   "Keep In") is therefore done as **Invert then Hide**.
6. Undo/Reset map to `TreeStore.undo_clip()` / `TreeStore.reset_clip()` — `clip_by_indices_exclude`
   pushes the removed-index delta onto the `clip_history` deque; `undo_clip` re-adds that delta
   to `clip_indices` (keep-mask + `flatnonzero`), so Undo unwinds the last Hide.

### Individual (tree) creation flow

- "Create Tree" button → `MistApp._on_create_tree`: prompts for a name via `QInputDialog`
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
- `RightPanel.update_tree_list(tree_names, tree_colors, tree_locked)` rebuilds the "個体一覧" row
  list (`sig_tree_visibility(tree_id, visible)` from each row's `_EyeToggle`);
  `MistApp._on_tree_visibility` calls `TreeStore.set_tree_visible(tree_id, visible)` (updates
  `view_state["tree_visible"]` and recomputes `visible_indices`/`selectable_indices`), resets
  `self._selected`, and refreshes the scene.
- Double-clicking a name label in the "個体一覧" list starts inline editing (`_InlineEditLabel`
  in `ui/widgets.py`): the label is replaced by a `QLineEdit` pre-filled with the current name.
  Enter or focus-out confirms the new name (emits `RightPanel.sig_tree_renamed(tree_id, new_name)`
  → `MistApp._on_tree_renamed` → `TreeStore.rename_tree` + `project_io.save_project_meta`);
  ESC cancels with no change. Empty or whitespace-only input is ignored.

### Remain classification (REMAIN_ID = -1)

A special `tree_assignments` value, distinct from individuals, that lets a source be
marked "done": `0` (unclassified) means "not yet processed", while `REMAIN_ID` (remain) means
"seen and intentionally discarded as noise/floating points". Unlike individuals, remain is a
single global bucket for show/hide purposes (one fixed gray color, one show/hide toggle, no
per-id lock/color/rename). Unlike a normal global bucket, each source's remain points can still be
selected, reverted, and highlighted individually via the Remain section's per-source count rows.

- Right-clicking a row in the "Source" list opens a `QMenu` (`RightPanel._show_source_context_menu`,
  wired via `row.customContextMenuRequested` in `update_sources`) with a "未分類点をRemainへ移動"
  action, disabled when that source's unclassified % is already 0. Selecting it emits
  `sig_source_transfer_remain(source_id)` → `MistApp._on_source_transfer_remain` →
  `TreeStore.transfer_unclassified_to_remain(source_id)`, which sets every currently-`0` point in
  that source's `tree_assignments` to `REMAIN_ID` (points already belonging to an individual are
  untouched) and recomputes `visible_indices`. This is independent of the current 3D selection
  (`self._selected` is not read or cleared) — it operates on the source's entire unclassified
  pool. Since `unclassified_percent()` only counts `== 0`, doing this for every source until each
  shows 0% is how "completion" is represented (no separate badge/UI for it).
- The right panel has a third section, "Remain", at the same level as "Source"/"Tree"
  (`RightPanel._make_remain_section`, added to the same `QSplitter`). Mirroring the Source/Tree
  layout, its bold `_section_label` is followed directly by a header row (no sub-group captions):
  a single all-visibility `_EyeToggle` next to a gray `REMAIN_COLOR` legend square (`_remain_eye`,
  emits `sig_remain_visibility(bool)` → `MistApp._on_remain_visibility` →
  `TreeStore.set_remain_visible`) on the left, and a right-aligned total-count label (gray, via
  `_format_point_count` — formats counts as `"<n> pt"`/`"<n/1000:.1f>k pt"`/`"<n/1e6:.1f>M pt"`),
  then a separator and the list. The body lists one `_ClickableRow` per source with `count > 0`
  (name left, remain count in gray right) —
  `RightPanel.update_remain(remain_counts, source_names, visible)`
  rebuilds these into `self._remain_rows: dict[int, QWidget]`, sourced from
  `TreeStore.remain_counts()` (`== -1`). `MistApp._refresh_remain_panel()` is the single helper
  that calls `update_remain`.
- Remain rows follow the same left-click/right-click split as Source rows: left-click
  (`_on_remain_row_clicked`) toggles that row's highlight only (no menu); right-click
  (`_show_remain_context_menu`, same "force-highlight-if-not-already" pattern as
  `_show_source_context_menu`) opens a `QMenu` with a single "未分類に戻す" action that emits
  `sig_remain_revert(source_id)` → `MistApp._on_remain_revert` →
  `TreeStore.revert_remain_to_unclassified(source_id)` (sets that source's `REMAIN_ID` points
  back to `0`).
- **Three-way exclusive highlight**: Source, Tree, and Remain each have their own
  `_highlighted_*_id` field in `RightPanel`, but only one is ever non-`None` at a time.
  Highlighting a Remain row (`_on_remain_row_clicked`/`_show_remain_context_menu`) clears Source/
  Tree highlight (`_apply_row_highlight(..., None)` + `sig_source_highlighted.emit(-1)` +
  `sig_tree_highlighted.emit(-1)`) and emits the parallel `sig_remain_highlighted(source_id)`
  channel; conversely, `_on_source_name_clicked`/`_on_tree_name_clicked`/`_show_source_context_menu`/
  `set_highlight` all call `RightPanel._clear_remain_highlight()` to clear Remain's highlight (list
  + `sig_remain_highlighted(-1)`) whenever Source/Tree gets highlighted. `MistApp._highlighted_remain_source_id`
  mirrors `_highlighted_source_id`/`_highlighted_tree_id` and is set via `_on_remain_highlighted`.
- Rendering: in `_redraw()`, remain points are drawn **per source** as a `"remain_far:<source_id>"`
  layer, colored `HIGHLIGHT_COLOR` (white) when `source_id == self._highlighted_remain_source_id`
  else gray `REMAIN_COLOR = [0.5, 0.5, 0.5]` (also defined in `ui/right_panel.py` for the legend
  square). These layers participate in the same decimation budget as `src:`/`tree:` layers (counted
  in `total`/`step`). Show/hide is enforced upstream in `_update_visible_indices` (hidden remain
  points are absent from `visible_indices`), so `_redraw` needs no per-toggle special-casing.
- `MistApp._on_identify_pick` reports remain points distinctly: when the picked point's assignment
  is `REMAIN_ID` the label reads `"remain / <source name>"` and clears any existing source/tree
  highlight (Identify does not set the Remain highlight channel).
- LAS export: `_on_export_points` writes each selected source's `REMAIN_ID` points to
  `remain/<stem>.las`. Unclassified export still filters `== 0`, so remain points never leak into
  `sources/`. The export dialog is fed `remain_counts()`. Persistence needs no special handling —
  `trees/<id>.npz` stores the raw `tree_assignments` array (including `-1` values) and round-trips
  through save/load unchanged; `TreeStore.load_segmentation` also folds any legacy `-2`
  (remain-near, from the removed "抽出" feature) back to `REMAIN_ID` on load.

### 所属確認 (Identify)

A click-to-inspect pick mode that reports which source/individual a point belongs to, separate
from polygon selection:

- "Identify Point" button (`LeftPanel._btn_identify`) → `sig_identify_pick` →
  `MistApp._on_start_identify`: warns if no sources are loaded yet, otherwise calls
  `PointCloudScene.start_identify_mode()` and the button relabels to "Pick point... (Esc to
  cancel)" until a pick completes or is cancelled (`LeftPanel.reset_identify_button()`).
- The next left-click in the scene calls back `MistApp._on_identify_pick(screen_pt)`, which scans
  `TreeStore.view_state["visible_indices"]` (same candidate set the camera-pivot pick uses),
  projects each source's candidate points via `PointCloudScene.world_to_screen` and finds the
  nearest one within `CENTER_PICK_RADIUS_PX` screen pixels.
  - If `tree_assignments` is `0` at that point, it highlights the owning source
    (`self._highlighted_source_id`); otherwise it highlights the owning individual
    (`self._highlighted_tree_id`) — mirroring the same highlight state the right-panel name-click
    highlighting uses (`RightPanel.set_highlight`).
  - `PointCloudScene.show_pick_label(text)` draws a small Qt overlay label ("source / <name>" or
    "tree / <name>") near the cursor; `hide_pick_label()` removes it.
  - Sets `self._identify_active = True` and calls `_redraw()` to apply the highlight color.
- Escape (see "Keyboard" below) cancels an in-progress pick via
  `PointCloudScene.cancel_identify_mode()` + `hide_pick_label()` +
  `LeftPanel.reset_identify_button()`, and additionally — if a pick result is currently shown
  (`self._identify_active`) — clears the highlight (`_highlighted_source_id`/`_tree_id` reset,
  `RightPanel.set_highlight(None, None)`) and redraws, so Escape both cancels pending picks and
  dismisses the last identify result.

### Color customization

- Each row in `RightPanel`'s source/individual lists (built by `update_sources`/
  `update_tree_list`) shows a `_LockToggle` lock button, an `_EyeToggle` visibility button, and a
  `_ColorSwatch` for `source_colors[source_id]` / `tree_colors[tree_id]`. Individual rows use
  `_InlineEditLabel` for the name (double-click to rename — see "Individual (tree) creation flow"
  above); source rows use `_ClickableLabel` (no rename).
- Single-clicking a source or individual name **highlights** it: the row gets a green background
  and that source's/individual's points are recolored white (`HIGHLIGHT_COLOR`) in the 3D view.
  `RightPanel` tracks `_highlighted_source_id`/`_highlighted_tree_id` (only one highlight at a
  time, across both lists), emits `sig_source_highlighted(id)` / `sig_tree_highlighted(id)` (`id`
  ≥1 to highlight, `-1` to clear) → `MistApp._on_source_highlighted` / `_on_tree_highlighted`
  set the mirror `MistApp._highlighted_source_id`/`_highlighted_tree_id` and `_redraw()`. Clicking
  the same name again toggles the highlight off. Highlight is view-only — never persisted.
- Clicking a swatch opens `_show_palette_popup` (a popup grid of the `PALETTE_COLORS`). The cell
  matching the row's current color (passed as `current=`) is marked with an × overlay (`_cross_icon`,
  drawn black or white depending on that cell's luminance) so the active color is identifiable.
  Picking a color emits `sig_source_color_changed(source_id, color)` /
  `sig_tree_color_changed(tree_id, color)` → `MistApp._on_source_color_changed` /
  `_on_tree_color_changed` → `TreeStore.set_source_color` / `set_tree_color`, then
  `RightPanel.update_sources` / `update_tree_list` (to refresh the swatch) and `_redraw()`
  (to recolor the points in the scene).
- Toggling a `_LockToggle` emits `sig_source_lock_changed(source_id, locked)` /
  `sig_tree_lock_changed(tree_id, locked)` → `MistApp._on_source_lock_changed` /
  `_on_tree_lock_changed` → `TreeStore.set_source_locked` / `set_tree_locked` (updates
  `view_state["source_locked"]`/`view_state["tree_locked"]` and recomputes
  `selectable_indices`). No redraw is needed since `visible_indices` is unchanged.
- Color changes are **runtime-only and never persisted** — `project.json` does not store colors,
  so reopening the project reassigns every source/individual its `PALETTE_COLORS`-by-id default
  (any manual swatch picks are lost). See "Project persistence" above.
- Each list's header has its own `_EyeToggle` (`RightPanel._source_eye_all` / `_tree_eye_all`,
  initialized checked) that shows/hides every row in that list at once, independent of each row's
  individual `_EyeToggle`. Toggling it emits `sig_source_all_visible(visible)` /
  `sig_tree_all_visible(visible)` → `MistApp._on_source_all_visible` / `_on_tree_all_visible`,
  which call `TreeStore.set_source_visible`/`set_tree_visible` for every source/tree id and then
  refresh `RightPanel`'s row toggles to match before redrawing.

### Height clip

The "Height Clip" group in the side panel has Z min/Z max `QSlider`s (each with a label
showing the current value, internally scaled to integers via `HEIGHT_SLIDER_SCALE=100`) plus
"Apply" and "Reset" buttons. The two sliders clamp each other — moving the min
slider above the max slider's value (or vice versa) drags the other slider along to keep
min <= max.

- After project open/import, `MistApp` calls `LeftPanel.set_height_bounds(z_min, z_max)` with
  the combined Z range of all loaded sources, which stores `self._z_bounds = (z_min, z_max)`,
  sets each slider's range to the full data range, sets both sliders to that full range, and
  updates the value labels (does not emit `sig_height_range_changed`).
- "Apply" → `sig_height_range_changed(z_min, z_max)` → `MistApp._on_height_range_changed` →
  `TreeStore.set_height_range((z_min, z_max))`, then clears `self._selected` and redraws.
- "Reset" → `LeftPanel._on_height_reset_clicked` emits `sig_height_range_reset` →
  `MistApp._on_height_range_reset` → `TreeStore.set_height_range(None)`, then clears
  `self._selected` and redraws; it also calls `set_height_bounds(*self._z_bounds)` to reset
  both sliders back to the full data range.
- While either slider is being dragged, `LeftPanel` emits `sig_height_range_preview(z_min, z_max)`
  → `MistApp._on_height_range_preview` → `PointCloudScene.set_height_clip_preview`, which draws two
  translucent `Plane`s (blue at z_min, orange at z_max) spanning the data's XY extent
  (`MistApp._xy_bounds`, captured on open/import) so the user sees the cut planes before applying.
  `_on_height_range_changed`/`_on_height_range_reset` call `scene.hide_height_clip_preview()` to
  remove them. The preview is purely visual — it does not change `visible_indices`.
- Since `_update_visible_indices` applies `height_range` to `visible_indices`, polygon
  selection, individual creation, and other `visible_indices`-driven features automatically
  respect the height clip with no extra wiring.

### Export

"Export LAS" button (in `LeftPanel`, below "Import LAS", icon `ti-file-export.svg`) →
`sig_export_las` → `MistApp._on_export_points`:

- If both `TreeStore.source_names` and `TreeStore.tree_names` are empty, warns and returns.
- Otherwise opens `ExportSelectionDialog.get_selected_ids` (`ui/export_dialog.py`), which lists
  every source, every individual, and every source that has remain points (each source/individual
  with its color swatch, all checked by default) plus "全選択"/"全解除" buttons, and returns
  `(selected_source_ids, selected_tree_ids, selected_remain_source_ids)` or `None` if cancelled.
  The remain listing is gated on `TreeStore.remain_counts()` (see "Remain classification").
- If both selected-id lists are empty, warns and returns.
- Otherwise prompts for an output folder via `QFileDialog.getExistingDirectory`.
- For each selected `source_id`, gathers that source's **unclassified** points
  (`tree_assignments[source_id] == 0`) — independent of current
  `clip_indices`/`tree_visible`/`source_visible`/`height_range` — and writes them via
  `core.las_io.save_las(folder / "sources" / f"{Path(source_names[source_id]).stem}.las", xyz)`.
  Sources with zero unclassified points are skipped.
- For each selected `(tree_id, name)`, gathers that individual's points across all sources
  (`tree_assignments[source_id] == tree_id`) and writes them via
  `core.las_io.save_las(folder / "trees" / f"{name}.las", xyz)`. Individuals with no points
  are skipped.
- Output LAS files contain only xyz (no intensity/other attributes, matching what `TreeStore`
  retains); tree filenames are the individual name as-is (no sanitization).
- For each selected remain source, `REMAIN_ID` points are written to `remain/<stem>.las` (see
  "Remain classification"). The unclassified export above filters `== 0`, so remain points never
  appear under `sources/`.

### Progress / busy dialogs

Long-running operations show a modal `QProgressDialog` (no cancel button) so the UI does not look
frozen:
- `_open_project` and `_on_import_las` use a **determinate** dialog that advances per file, with
  `_on_import_las` further driving it per chunk via `load_las`'s `on_progress` callback.
- `MistApp._show_busy(message)` creates an **indeterminate** (range 0–0) "処理中" dialog and is
  used by polygon-selection projection, Hide clipping, and Undo/Reset.

All of these call `QApplication.processEvents()` to repaint, and the caller is responsible for
`dlg.close()` when done.

### Scene layer convention

`MistApp._redraw()` is the single place that turns `view_state["visible_indices"]` +
`self._selected` into Vispy `Markers` layers, tracked in `PointCloudScene._markers` by string id:
- `src:<source_id>` — unclassified, non-selected points for a source (color from
  `TreeStore.source_colors[source_id]`, or `HIGHLIGHT_COLOR` white when that source is highlighted)
- `tree:<tree_id>` — non-selected points belonging to individual `tree_id`, combined across
  all sources (color from `TreeStore.tree_colors[tree_id]`, or `HIGHLIGHT_COLOR` white when that
  individual is highlighted)
- `remain_far:<source_id>` — non-selected remain points (`tree_assignments == REMAIN_ID`) for that
  source, gray `REMAIN_COLOR`, or `HIGHLIGHT_COLOR` white when that source's remain is highlighted
  via the Remain section (see "Remain classification").
- `sel` — all currently-selected points, combined into a single layer regardless of source or
  classification (`SELECTED_COLOR`)

Per source, `_redraw` buckets `visible_indices` by assignment id in
one pass (stable `argsort` + `np.unique(return_index=True)` — no per-tree full scans) and
subtracts the selection with mask indexing, not `setdiff1d`.

**Interaction LOD (dual pre-uploaded buffers, CloudCompare-style)** — display-only; selection/
clip/export read TreeStore, never the display layers. `set_layer()` only *registers* a layer's
content; `commit_layers()` (called once at the end of `_redraw`, after all `set_layer` calls —
mandatory) uploads each layer into **two** `Markers` sets with a global stride
`step = ceil(total_visible / budget)`: a static set capped at `STATIC_BUDGET` (8M, idle
display + VRAM cap) and a LOD set capped at `INTERACTIVE_BUDGET` (1M, shown during camera
interaction). Both budgets are constants at the top of `ui/scene.py`, and their defaults are
**sized for integrated-GPU machines (no dedicated GPU)** — raise them for stronger GPUs. When
`total <= INTERACTIVE_BUDGET` no LOD buffers are created at all (`_lod_needed=False`). Camera
interaction (left/right drag via `_on_mouse_press`/`_on_mouse_release`, wheel zoom via a
`mouse_wheel` subscription + 0.3 s one-shot `Timer`, and the `set_camera_center` animation)
flips between the two sets with `.visible` only — zero uploads during interaction, so drag
start/stop has no hitch (hidden visuals are skipped early in vispy's draw traversal).
`_apply_layer_visibility()` is the single place visibility is decided
(`_active_layers` × `_lod_active` × `_lod_needed`). `commit_layers` skips re-uploading a layer
when xyz/color/size *and both strides* match the previous upload (cache includes the steps, so
crossing a budget threshold correctly re-uploads everything). This differs from the removed
`MAX_DISPLAY_POINTS` decimation deliberately: decimation only during interaction, full quality
(up to `STATIC_BUDGET`) when idle, and buffers are pre-uploaded rather than re-sliced per redraw.

`clear_all_layers()` / `set_layer()` + `commit_layers()` are the only ways layers should be
manipulated; don't reach into `_markers`/`_lod_markers` directly from `main.py`. The rotation-pivot gizmo (`_center_marker` + axis lines +
circles) and the height-clip preview planes (`_height_planes`) are separate Vispy visuals, not
part of `_markers`.

### Camera

`ui/scene.py` defines `_PanRightCamera(scene.cameras.TurntableCamera)` which remaps right-drag
to panning (computed manually from azimuth/elevation) while left-drag remains the default
turntable rotation. Left-click/right-click are also overloaded for polygon-selection vertex
add/confirm when in polygon mode — `view.camera.interactive` is toggled to avoid conflicts.

"Set Center"/"Set Pivot" button → `start_center_pick_mode()`: the next left-click finds the
nearest selectable point (`TreeStore.view_state["visible_indices"]`, within `CENTER_PICK_RADIUS_PX`)
and calls `set_camera_center()`, which animates `view.camera.center` to the picked point over
~0.3 s (smoothstep eased, via a 60 fps `Timer`). While the camera is being rotated, a yellow
rotation-pivot gizmo (center dot + colored XYZ axis segments + three axis-aligned circles, sized
relative to `camera.distance`) is shown at `view.camera.center` (CloudCompare-style); it's hidden
again on mouse release and during polygon/center-pick mode.

`PointCloudScene.world_to_screen(world_pts)` returns `(canvas_xy, valid)`, not just `canvas_xy`:
perspective projection gives points behind the camera a negative homogeneous W, and dividing by a
negative W flips the projected position into the visible screen rect, which used to let
behind-camera points get falsely picked up. `valid` is `True` only where `W > 0`; all callers
— `MistApp._on_polygon_selected` (polygon hit-test, via `_select_in_polygon`'s equivalent `w > 0`
check), `_on_center_pick` (pivot pick), and
`_on_identify_pick` (identify pick) — AND/mask their candidate points with `valid` (or set their
distance to `inf` where invalid) before taking the nearest/inside match, so points currently
outside the camera's forward view can no longer be selected, picked, or identified.

Internally `world_to_screen` projects with the composed 4×4 matrix from
`screen_projection_matrix()` (one matmul, no per-link ChainTransform intermediates), verified per
call against the chain transform on a ≤1024-point sample (`verify_projection_matrix`); on
mismatch it transparently falls back to the chain path (`_map_via_chain`). The API is unchanged.

### Keyboard

`MistApp.keyPressEvent` owns all keyboard handling. Escape is handled first: it cancels
polygon selection (`PointCloudScene.cancel_polygon_selection`), center-pick mode
(`cancel_center_pick_mode`), and identify mode, resets the "Set Center" button label via
`LeftPanel.reset_center_pick_button()`, then calls `event.accept()` + `return` to stop Qt event
propagation.

After the Escape branch, `keyPressEvent` ignores auto-repeat (`event.isAutoRepeat()`) and maps
the "Selection" group actions (everything except Create Tree) to shortcut keys:

| Key | Action | Routed to |
|---|---|---|
| `Space` | Start (polygon select) | `self.panel._btn_polygon.click()` — uses the button so the red active-state highlight and the "load LAS first" guard both apply |
| `H` | Hide (hide selected points) | `_on_hide_selected` |
| `I` | Invert (invert selection) | `_on_invert_selection` |
| `D` | Deselect | `_on_clear_selection` |
| `R` | Reset clip | `_on_clip_reset` |
| `Ctrl+Z` | Undo clip | `_on_clip_undo` |

The single-letter keys only fire when `event.modifiers() == Qt.NoModifier` (so `Ctrl+Z` is not
confused with bare `Z`, etc.). `H`/`D` rely on their target slots' own `if not self._selected:
return` guard, mirroring the buttons being enabled only when a selection exists — no extra check
is needed in `keyPressEvent`. The "Selection" `QToolButton`s are created with
`setFocusPolicy(Qt.NoFocus)` (in `LeftPanel._make_clip_group`'s `_clip_tool_btn`) so a focused
button never swallows `Space` and double-triggers Start. Each button also carries a
`setToolTip` that names its key.

`SceneCanvas` is created with `keys=None` (not `keys='interactive'`). Vispy's `'interactive'`
preset automatically binds Escape → `canvas.close()` at the Vispy event level, which fires
before Qt's propagation and causes the 3D view to disappear. `keys=None` disables all Vispy
built-in key bindings, leaving full control to Qt's `keyPressEvent`.
