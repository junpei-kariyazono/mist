# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MIST (Manual Individual tree Segmentation Tool) — a PyQt5 + Vispy desktop app for manually
segmenting individual trees out of LiDAR point clouds (LAS/LAZ files).

## Running

```
python main.py [optional_project_folder_path]
```

If a folder path is passed, it must already be a project folder — it is opened automatically
on startup (calls `_open_project` after the window is shown) the same way "Open Project" would;
a folder that isn't a project shows a warning instead of being silently created. Otherwise use
"New Project" to create a fresh project folder, "Open Project" to open an existing one (it
refuses anything that doesn't already look like a project), and "Close Project" to close the
current one and return to the startup state. Then use "Import LAS" to add `.las`/`.laz` source
files to the open project. Importing does **not** display anything — right-click a row in the
right panel and choose ロード to bring a source or individual into the 3D view (see "Lazy
loading").

Dependencies are pinned in `requirements.txt` (`PyQt5`, `vispy`, `numpy`, `laspy`, `scipy`) and
installed in `.venv`. Tests are pytest-based and cover `core/` only (no GUI):

```
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -m pytest tests/ -q
```

There is no lint config or build step in this repo.

## Architecture

```
main.py     - MistApp (QMainWindow): wires UI signals to TreeStore operations, owns the
              point-in-polygon selection logic and orchestrates scene refreshes.
core/
  las_io.py     - save_las: writes an xyz-only (N,3) array to a LAS file. This module no
                  longer reads LAS — the import path is project_store.import_las_to_npy,
                  which never materialises the whole cloud in RAM (v3 §10.1)
  project_store.py - the only module that reads/writes the project folder (json_version:3,
                  see "Project persistence"): `project.json` (the pointer), `raw/` (immutable
                  source coordinates), `revs/<rev>.json` (per-generation catalogs), `data/`
                  (per-object, per-generation arrays). Path resolution (`raw_xyz_path` /
                  `assignment_path` / `tree_dir`), the rev-id allocator (`new_rev_id`) and its
                  `utc_now_iso` timestamp helper, `empty_catalog` (the first generation of a
                  fresh project), the generation commit (`commit_catalog` → `write_pointer`,
                  the sole commit point), `find_latest_rev` (pointer-loss recovery, v3 §6.3),
                  `check_refs` (existence-only validation), `collect_garbage`, and
                  `import_las_to_npy` all live here. Holds no manifest/commit-staging code —
                  writes never touch an existing file (v3 §5.3). `looks_like_project` is the
                  predicate `New Project`/`Open Project` use to decide which one applies to a
                  chosen folder — `project.json` exists or `find_latest_rev` finds a catalog;
                  it deliberately never looks at `json_version` (docs/project_open_close_plan.md)
  tree_store.py - TreeStore: the in-memory model — two disjoint point pools (unclassified
                  per source / classified per individual), their visibility & clip state,
                  and the pending edits to be written back on save (memory model unchanged
                  by the v3 persistence rewrite, docs/data_structure.md §6)
  format_utils.py - GUI-independent display helpers used by the right panel and the Height Clip
                  UI: format_point_count ("5.2M pt"-style formatting), clamp_height_range
                  (docs §11.4), square_xy_extent and height_slider_bounds (Height Clip preview
                  plane / Z slider range), plus SCENE_BG_RGB and 7 pure functions for the
                  bottom-overlay RangeSlider/HeightClipBar — slider_x_at/slider_value_at (value
                  ⇔ x coordinate), nearest_handle, clamp_handles, dim_color (the out-of-range
                  dark layer color, mixed toward SCENE_BG_RGB rather than plain-multiplied so a
                  dark source color never sinks into the background), overlay_bottom_rect (the
                  bottom-center overlay's (x,y,w,h)) and format_height_range (the left panel's
                  "Range: 12.30 – 18.40" / "Range: off" label), all used by
                  ui/height_clip_bar.py and ui/scene.py's SceneCanvas bgcolor
                  (docs/height_clip_bottom_bar_plan.md §5.1). No Qt import, so it's covered by
                  the pytest suite alongside the rest of core/.
  adjacency.py    - bbox_gap_xy / AdjacentItem / find_adjacent: GUI-independent adjacency search
                  for "load adjacent sources/individuals" (docs/adjacent_load_plan.md). Reads only
                  the catalog's cached bbox per object, never raw point data, so results never
                  depend on load state (docs §8.5 addendum). Distance is XY-horizontal only (Z is
                  never in the formula) — the Euclidean gap between two bboxes, not per-axis. Also
                  holds source_remaining_points(entry) — a source's unclassified point count
                  (n_points - n_assigned), catalog-cache only, no npy read
                  (docs/adjacent_skip_empty_plan.md §3.1) — the single definition
                  ui/adjacent_load_dialog.py imports to decide which rows the adjacent-load dialog
                  can check; find_adjacent itself is unchanged and still returns those rows (the
                  "which candidates exist" and "which are worth loading" layers stay separate, same
                  doc §2.4). No Qt import, covered by the pytest suite alongside the rest of core/.
  object_table.py - SourceRow/TreeRow + build_source_rows/build_tree_rows/estimate_*_bytes/
                  format_bytes: GUI-independent row data for the Advance table
                  (ui/advance_table_dialog.py, docs/advance_table_plan.md). Reads only the
                  catalog's cached fields (never opens a .npy), so unloaded objects render with
                  the same fields as loaded ones; load state/dirty flags are deliberately not
                  included here since they're TreeStore memory state, not catalog state. Also
                  holds SOURCE_BYTES_PER_POINT/TREE_BYTES_PER_POINT (moved from
                  ui/adjacent_load_dialog.py so both callers share one definition). No Qt import,
                  covered by the pytest suite alongside the rest of core/. Also holds `LoadedRow` /
                  `build_loaded_rows`, which measure the in-memory pools (点数 and bbox) instead
                  of reading the catalog — same no-Qt, no-`.npy` property, different source of
                  truth (ui/loaded_table_dialog.py, docs/loaded_advance_table_plan.md).
  cloud_distance.py - build_index/min_distance/min_distance_to_many: C2C (cloud-to-cloud)
                  shortest-distance calculation for the loaded Advance table's `C2C (m)` column
                  (docs/c2c_distance_plan.md). Reads only in-memory `xyz` arrays passed in by the
                  caller — never opens a `.npy` or the catalog, and doesn't import `TreeStore` or
                  Qt, so it's covered by the pytest suite. Distance is 3D (XYZ Euclidean) —
                  deliberately different from adjacency.py's XY-horizontal-only gap, since C2C's
                  purpose (how close is this individual to its neighbors) breaks if Z is dropped
                  (two overlapping crowns would read as distance 0). The KD-tree is built once on
                  the target side only; a coarse upper bound from a strided subsample of the other
                  cloud lets the box-outside points be discarded before the exact query — this is
                  an exact result, not an approximation (see the module docstring for the proof),
                  as long as the optional `step` argument is left at its default `None`. `main.py`
                  passes `step=DEFAULT_DOWNSAMPLE_STEP` (10, i.e. ~10% of points) in production —
                  huge (multi-million-point) clouds made KD-tree construction and the box-mask
                  pass take seconds, so both the target and each "other" cloud above
                  `_DOWNSAMPLE_MIN_POINTS` (100k points; smaller clouds are already fast, so
                  decimating them would only cost accuracy for no speedup) get reduced via a plain
                  `xyz[::step]` stride before anything else runs. A strided subset is still a
                  subset, so the reported distance can only be ≥ the true minimum — never smaller
                  — the same one-directional safety property the exact/default path already
                  relies on, just applied to the actual point arrays instead of only the coarse
                  upper-bound sample. (A denser, adaptive voxel-grid version of this was tried
                  first and rejected — see docs/c2c_distance_plan.md §11 vs §12 — because
                  detecting whether decimation is worthwhile cost about as much as the KD-tree
                  build it was meant to avoid.)
  text_match.py   - normalize_for_search/matches_query: GUI-independent name search for the
                  Advance table's search bar (docs/advance_search_plan.md). NFKC-normalizes and
                  casefolds both sides before comparing (so full-width and half-width-kana input
                  match), splits the query on whitespace and ANDs the tokens, and treats an
                  empty/whitespace-only query as "match everything". No Qt import, covered by the
                  pytest suite alongside the rest of core/.
ui/
  left_panel.py - LeftPanel: left sidebar. Buttons outside the "Selection & Clip" group are
             QPushButton with icon-left, ordered New Project / Open Project / Close Project /
             Import LAS / Export LAS (docs/project_open_close_plan.md), plus a
             "ビュー操作" group with the "Set Center" pivot button — it
             relabels to "Set Pivot" once reset — and an "Identify Point" button below it, see
             "所属確認 (Identify)"). `LeftPanel.set_project_open` (toggled by
             `MistApp._open_project`/`_close_current_project`) drives all three project
             buttons in opposite directions: "Close Project" is grayed out while **no**
             project is open, and "New Project"/"Open Project" are grayed out **while one
             is** (docs/project_open_close_plan.md §12) — switching projects therefore
             always goes through Close first, so a load/save never happens implicitly
             behind a project swap. "Import LAS"/"Export LAS" are deliberately left out of
             that toggle (always clickable, warning dialog when no project is open).
             There is no Save Project button — saving is automatic
             (see "Project persistence"). "Export LAS" opens `ExportSelectionDialog` via
             `sig_export_las` → `MistApp._on_export_points` (see "Export"). There is no
             Verify/Repair button — v3 has no repair path (see "Validation").
             "Selection & Clip" group uses QToolButton (icon-above, label-below, 54 px tall, 2-column
             layout with QSizePolicy.Ignored for equal widths): Start / Deselect, Hide / Invert,
             Undo / Reset, Create Tree. "Hide" emits sig_hide_selected (hide the selected points)
             and "Invert" emits sig_invert_selection (invert the current selection); "keep only the
             selection" is done as Invert→Hide. Module-level _svg_icon() / _png_icon() helpers
             load Tabler SVG and custom PNG assets respectively. Communicates upward only via pyqtSignal.
             "Height Clip" group (`_make_height_clip_group`) is now just 4 widgets, stacked
             vertically — the heading, a `Range: 12.30 – 18.40` / `Range: off` label
             (`core.format_utils.format_height_range`), then `Edit` and `Reset` side by side in
             an equal-width `QHBoxLayout` row (both `QSizePolicy.Expanding`, stretch 1 each) —
             with no sliders and no Apply button (docs/height_clip_bottom_bar_plan.md §3.1). The
             dual-handle range slider and Apply/
             Cancel live in `ui/height_clip_bar.py: HeightClipBar`, built here
             (`self._bar = HeightClipBar()`) but never added to this layout — `LeftPanel.
             height_clip_bar` (property) hands it to `MistApp._setup_ui`, which parents it onto
             the 3D view via `scene.attach_bottom_overlay` (see "scene.py" and "Height clip"
             below) instead of stacking it under the 3D view in a layout, so entering/leaving
             Edit never resizes the 3D viewport. `_apply_height_edit_state` (the sole place that
             reflects `_height_edit`) now also toggles the bar's visibility and relabels the
             `Edit` button to `Cancel` — kept enabled, not disabled — while it's shown; Apply
             stays bar-only, but Cancel now has **three** entry points (the bar's own `Cancel`,
             the side panel's `Edit` button relabeled `Cancel`, and `Esc`), all routed through the
             same `cancel_height_edit()`. This reverses `docs/height_clip_bottom_bar_plan.md`
             §8's earlier rejection of keeping the side-panel button pressable as Cancel (that
             row's rejection reasoning — two exits scatter attention, and a button reading
             `Editing…` looks like status, not something to press — no longer fully applies now
             that the button's text itself says `Cancel`); the bar's own `Cancel` was deliberately
             kept alongside it rather than removed, per a later user decision (§8 note,
             2026-09-22). `HEIGHT_SLIDER_SCALE` is gone — values are floats end to end,
             since `QSlider`'s integer requirement was the only reason for that scaling.
  height_clip_bar.py - `RangeSlider` (a hand-built dual-handle `QWidget`, not `QSlider` — a
             single slider reads as "one range" better than the old two separate bars, and lets
             the filled band between the handles be painted) + `HeightClipBar` (Z label +
             RangeSlider + Apply/Cancel), the floating bar shown at the bottom-center of the 3D
             view only while Height Clip is in Edit mode (docs/height_clip_bottom_bar_plan.md
             §5.2). All coordinate math (value/x conversion, nearest-handle hit-testing, bounds
             clamping) is delegated to the pure functions in `core/format_utils.py` — this file
             holds no arithmetic of its own. `RangeSlider.sig_moved` fires on every drag tick /
             arrow-key nudge / click-jump (but not when the clamped value comes out unchanged —
             e.g. a handle already pinned to an end being dragged further past it — `_apply_drag`/
             `_nudge_to` short-circuit before `update()`/the signal, docs/height_clip_slider_perf_plan.md
             §4.3); `sig_pressed` fires on mouse press, `sig_released` only on mouse release, so
             keyboard-driven changes emit neither. `RangeSlider.is_dragging()` reports whether the
             mouse button is currently down (set in `mousePressEvent`, cleared at the very top of
             `mouseReleaseEvent` — before its own early-return — so a stray release with no active
             handle still clears it). `HeightClipBar` turns those into the four signals `main.py`
             actually consumes: `sig_preview` (every tick, feeds the preview planes exactly as
             before) and `sig_committed` (dark/light-split re-splitting), plus
             `sig_interaction_started`/`sig_interaction_finished` (drives `MistApp`'s LOD
             overlay-interaction, see "Interaction LOD" below). **The debounce condition is
             conditional, not "never fires during a drag"** — `_on_slider_moved` only (re)starts
             the 150 ms single-shot `QTimer` when `RangeSlider.is_dragging()` is `False`; while
             dragging, the timer is never armed at all, and `sig_released` commits unconditionally
             on mouse-up instead. Earlier text here claimed "a continuous drag never lets that
             timer fire" because moving restarted the timer every tick — that was true only while
             the mouse kept moving; pausing mid-drag with the button still down fired it anyway
             (a very common way to end a drag), which is the bug
             docs/height_clip_slider_perf_plan.md §2.5/§3.3 fixed. The keyboard path (← → Home
             End, no release event) still relies on the timer exactly as before — that's its only
             remaining job. `_on_slider_released`/`_on_timeout` both emit `sig_committed` **before**
             `sig_interaction_finished` (never the reverse — reversing it would draw one full-res
             frame with the stale split before the LOD/split catch up, §4.6); `hideEvent` (Apply /
             Cancel / Esc / an unload collapsing Edit) stops the timer and ends the interaction too,
             so every exit from Edit is covered and idempotent. Both widgets ignore `wheelEvent` so
             scrolling over the bar zooms the 3D view instead of doing nothing;
             `RangeSlider.keyPressEvent` likewise ignores `Key_Escape` so it propagates up to
             `MistApp.keyPressEvent` (Qt bubbles an unaccepted key event up the parent widget
             chain) instead of being swallowed here.
  right_panel.py - RightPanel: right sidebar, 2 groups (docs §11.1).
             - "Project" group (`_make_project_group` → `_make_project_body`) — the body is
               a single `ui/project_tree.py: ProjectTreeView` (`QTreeView` + `QStandardItemModel`,
               2 columns: Name / value), not a `QScrollArea` of row widgets
               (docs/project_panel_treeview_plan.md). Rewriting all rows on every
               load/unload/create-tree/rename used to cost 6.4s for a 2202-source project
               (row-widget `QScrollArea` geometry propagation, §3.2 of that doc); the tree
               view rebuilds the same 2202 rows in a few dozen ms (~7ms measured on Linux
               offscreen per the plan doc, ~30ms on a Windows dev machine — see the plan's §10
               follow-up for the measured numbers) — either way about two orders of magnitude
               faster. `_make_project_body` just constructs
               `ProjectTreeView` and wires its 5 outgoing signals
               (`sig_source_load_requested`/`sig_tree_load_requested`/
               `sig_adjacent_load_requested`/`sig_tree_renamed`/`sig_tree_unassign_requested`)
               straight through to `RightPanel`'s own same-named signals, plus
               `sig_context_menu_requested` → `RightPanel._on_project_context_menu` (menu
               assembly stays in `_show_load_menu`, unchanged in content/order/conditions —
               `ProjectTreeView` only selects the row and reports what was clicked). `RightPanel`'s
               public API is unchanged: `update_project_sources`/`update_project_trees` just
               forward to `ProjectTreeView.set_sources`/`set_trees`, and `main.py` needed zero
               changes for this rewrite. `ProjectTreeView` owns everything about how the panel
               looks and behaves: reads only the `project.json` cache (so unloaded rows still
               show a value), the `⇅`-selected metric (`set_metric_key`,
               `core.panel_metrics.PROJECT_METRICS`/`format_metric`), Source/Tree as two
               top-level "folder" items (`▾`/`▸` drawn as the first two characters of the
               folder item's own text, since `setRootIsDecorated(False)` — the standard branch
               indicator would leave the folder row's `#333` background missing its left 14px,
               docs/project_panel_treeview_plan.md §1.5), row sort order (`core.panel_metrics.
               sorted_ids`, called from Python — deliberately not a `QSortFilterProxyModel` or
               `view.setSortingEnabled`, since the "missing values sink to the bottom" /
               "an all-missing folder stays name-sorted" rules don't fit a plain
               `lessThan`, §1.2 of that doc), the loaded-status dot (two pre-built `QIcon`s set
               via `DecorationRole`, never a per-row `setStyleSheet`), individual rename
               (double-click or the context menu's "Rename" → `edit_tree_name` → the tree
               view's own inline cell editor; confirmation is `model.itemChanged`, guarded by a
               `_building` flag so a model rebuild is never misread as 2202 renames, and the
               resulting `sig_tree_renamed` is emitted via `QTimer.singleShot(0, ...)` so the
               caller's own rebuild never runs from inside the `itemChanged` handler), and
               left-click selection (the view's standard `SingleSelection`/`SelectRows` — unlike
               the old row-widget panel, a left click now selects too, not just right-click;
               still cosmetic only, not linked to the 3D view). Rebuilding the model
               (`refresh()`) preserves folder expand/collapse state, the selected row, and the
               scroll position across the rebuild (the old panel always jumped back to the top).
               No eye/lock/color here (docs §11.2) — Advance remains the place for bbox/rev/
               memory (docs/advance_table_plan.md §4.1). The group header itself is unchanged:
               `_GroupHeader` still carries two 22×18px icon buttons, both built by
               `_make_icon_button(icon_filename, tooltip)`: the **`⇅`** metric-picker
               (`ti-arrows-sort.svg`, menu in `_show_metric_menu`) and **Advance**
               (`ti-table.svg` — it opens a table; the word "Advance" survives only as the
               tooltip prefix, `sig_advance_requested`/`set_advance_enabled`,
               docs/panel_metric_column_plan.md §4.2-§4.6) — only the body beneath it changed.
             - "Loaded" group (`_make_loaded_group` → `_make_loaded_body`) — the body is
               a single `ui/loaded_tree.py: LoadedTreeView` (`QTreeView` + `QStandardItemModel`,
               5 columns: lock / eye / color-swatch / Name / value), not a row-widget +
               `QScrollArea` design (docs/loaded_panel_treeview_plan.md). Unlike Project's
               2-column tree, this one needs eye/lock/color-swatch per row — rather than a
               `QStyledItemDelegate` drawing all three in one cell, each gets its **own fixed-width
               column** with a `DecorationRole` `QIcon` (lock/eye icons built once in `__init__`,
               swatch icons cached per RGB tuple) — no per-row `setStyleSheet`, no per-row
               `QPixmap`, and the columns line up with the header for free (§1.1 of that doc).
               `_make_loaded_body` just constructs `LoadedTreeView` and wires its 10 outgoing
               signals (`sig_source_visibility`/`sig_tree_visibility`/`sig_source_lock_changed`/
               `sig_tree_lock_changed`/`sig_source_color_changed`/`sig_tree_color_changed`/
               `sig_source_highlighted`/`sig_tree_highlighted`/`sig_all_visible`/`sig_tree_renamed`)
               straight through to `RightPanel`'s own same-named signals, plus
               `sig_context_menu_requested` → `RightPanel._on_loaded_context_menu` (menu assembly
               stays in `_show_load_menu`, unchanged in content/order/conditions).
               `RightPanel`'s public API is unchanged: `update_loaded_sources`/`update_loaded_trees`/
               `set_highlight`/`set_loaded_distance_available` just forward to
               `LoadedTreeView.set_sources`/`set_trees`/`set_highlight`/`set_distance_available`,
               and `main.py` needed zero changes for this rewrite.
               Unlike Project, selection here **is** meaningful — a row's highlight drives the
               3D-view recolor and Identify (docs/unload_plan.md §3.2), so `LoadedTreeView` puts
               the highlight on the view's own standard selection (`SingleSelection`/`SelectRows`)
               instead of a separate hand-painted background: selecting a row emits
               `sig_source_highlighted`/`sig_tree_highlighted`, Source/Tree exclusivity is free
               (one selection model, not two ids manually kept in sync), and re-clicking the
               selected row clears the selection and emits `None` (`mousePressEvent` handles this
               directly rather than relying on Qt, which doesn't toggle-deselect on its own,
               docs/loaded_panel_treeview_plan.md §3.4). Three paths must *not* move that selection
               (§1.2 of that doc): clicking the lock/eye/swatch columns (`mousePressEvent` returns
               without calling `super()`), right-click (`_on_context_menu` only reads
               `indexAt(pos)`, never calls `setCurrentIndex` — the opposite of `ProjectTreeView`,
               which *does* select on right-click, a deliberate difference to watch for when
               porting logic between the two files), and `set_highlight`/`refresh()`'s own
               selection restore (both wrapped in a `_syncing` flag so they never emit
               `sig_*_highlighted` — emitting there would clear `MistApp._identify_active` and
               break Escape right after an Identify pick). Selecting the same row's lock/eye/swatch
               toggles it immediately (icon swapped in place, no full rebuild) and emits the
               visibility/lock signal — `main.py`'s handlers for those two don't rebuild the panel
               (a deliberate perf choice, docs/loaded_panel_folder_plan.md §4.3), so the toggled
               icon *is* the only visible feedback until some other change triggers a real
               `refresh()`. Color-swatch clicks reuse `ui.widgets._show_palette_popup`, now taking
               an optional `anchor_rect` (defaults to `anchor.rect()`) so the popup can anchor to
               the swatch cell's `visualRect(index)` instead of a whole owning widget
               (docs/loaded_panel_treeview_plan.md §4.5) — color changes *do* trigger
               `MistApp._refresh_source_panel`/`_refresh_tree_panel`, so the swatch icon is
               refreshed the ordinary way. `LoadedTreeView.refresh()` rebuilds the whole model, so
               it is for *content* changes (rows, names, colors, metric, sort order) — never for
               toggling eye/lock state, which is always written in place
               (docs/loaded_all_eye_refresh_plan.md §1.1); its body also runs wrapped in
               `setUpdatesEnabled(False)`/`True` so a mid-rebuild frame (column widths briefly
               reset when `model.clear()` drops the scrollbar) is never painted
               (docs/loaded_all_eye_refresh_plan.md §1.3). Folder rows (`Source`/`Tree`, same `▾`/`▸`-prefixed-text
               trick as Project) use `setFirstColumnSpanned` to draw across the full row width
               (column 0 alone is only the 22px lock column and would clip the folder label), which
               means `indexAt` on a folder row always reports column 0 — `mousePressEvent` checks
               "is this a folder row" *before* "is this a toggle column" for exactly that reason
               (checking column first would misfire the lock toggle on every folder click). The
               folder's row count (spanned rows can't show a second column) is drawn by a 20-line
               `_FolderCountDelegate` that paints past `super().paint()` at the row's right edge.
               The header's eye icon (column 1) toggles `sig_all_visible(bool)` on
               `sectionClicked` — like a single row's own eye, it updates every row's eye column
               in place via `LoadedTreeView.set_all_visible()` before emitting, never through
               `refresh()` (docs/loaded_all_eye_refresh_plan.md §1.1). Columns 3/4 (Name/value)
               still sort via the standard
               `setSortIndicator`, using the same `core.panel_metrics.sorted_ids` helper
               Project uses. The `⇅`-selected metric and its candidate list
               (`core.panel_metrics.loaded_metrics`, growing a `C2C` candidate after a C2C
               calculation, docs/c2c_panel_metric_plan.md) now live on `LoadedTreeView` itself
               (`metric_key`/`metric_specs` properties) rather than on `RightPanel` — `RightPanel`
               only reads them when building the `⇅` menu or its tooltip
               (`_update_loaded_metric_tooltip`), so the state has exactly one owner
               (docs/loaded_panel_treeview_plan.md §4.4). Individual rename is the Name cell's
               inline edit (`model.itemChanged`, gated by a `_building` flag, `sig_tree_renamed`
               emitted via `QTimer.singleShot(0, ...)` — same pattern as `ProjectTreeView`).
               Identify's scroll-to-row is one `scrollTo(index, QTreeView.PositionAtTop)` call
               inside `set_highlight` (expanding a collapsed folder first if needed) — the old
               30-line `_scroll_row_to_top` (`mapTo` + `adjustSize` + scrollbar-clamp workaround)
               is gone along with the row-widget/`QScrollArea` design it existed for. `RightPanel`
               keeps only `row_count()` (from the view, for `_update_loaded_buttons_enabled`) and
               `_on_loaded_context_menu` (reads `(viewport, pos, is_source, ident)` off the
               signal and calls the shared `_show_load_menu`, `loaded` always `True`) — every other
               piece of loaded-panel state (`_loaded_source_rows`/`_loaded_tree_rows`/
               `_loaded_sort_field`/`_loaded_metric_key`/`_highlighted_source_id`/
               `_highlighted_tree_id`/etc.) that `RightPanel` used to own is gone, since the view
               is now the single source of truth.
               `_section_label` (the plain banner used before Project's folder rewrite) has no
               callers left inside `right_panel.py` itself, but stays defined here because
               `ui/adjacent_load_dialog.py` still imports it — do not delete it
               (`ui/export_dialog.py` used to as well, until its v02 rewrite replaced the floated
               banner with a plain in-layout header bar, docs/export_select_header_plan_v02.md).
               It takes an optional `leading` widget placed before the icon/text with the left
               margin zeroed, used by `ui/adjacent_load_dialog.py`'s group-header checkbox to
               line up with the row checkboxes below it (docs/adjacent_select_header_plan.md §3.4).
             Highlight signals (`sig_source_highlighted` / `sig_tree_highlighted`) carry
             `int | None` directly (`pyqtSignal(object)`) rather than the old `id>=1 / -1`
             sentinel, so `MistApp` no longer needs its own `sid >= 1` decode (docs
             implementation_plan.md carryover note).
             Both groups' headers (`_GroupHeader`) are a clickable row with a `▾`/`▸` triangle on
             the left; clicking anywhere on the header toggles that group's body (the single
             QScrollArea, and for Loaded the "Unload All" button too) in and out. Collapsing
             fixes the container's `maximumHeight` to the header's height so the outer QSplitter
             actually shrinks (`_set_group_expanded`, docs/panel_collapse_plan.md); expanding clears
             it back to `QWIDGETSIZE_MAX`. Collapse state is not persisted. A trailing
             `layout.addStretch()` in `_setup_ui` (after `outer`) is required for the "both
             collapsed" case: `QSplitter` propagates its children's `maximumHeight` into its own,
             so `outer` itself shrinks once both groups are capped, and without a stretch=0 sink
             after it, Qt's box layout centers the now-tiny splitter in the panel instead of
             pinning it to the top (docs/panel_collapse_plan.md §10).
  project_tree.py - ProjectTreeView(QTreeView): the Project group's body (`QStandardItemModel`,
             2 columns). See the "Project" bullet under right_panel.py above for the full
             behavior; this entry is just the file pointer
             (docs/project_panel_treeview_plan.md). Public API: `set_sources`/`set_trees`
             (replace the panel's data and rebuild), `set_metric_key`/`metric_key` (the ⇅
             selection), `selected()` (`(kind, ident) | None`, used internally to restore
             selection across a rebuild), `edit_tree_name(tree_id)` (right-click "Rename"),
             `refresh()` (rebuild now — also called once from `__init__`, so the column header
             (`Name`/the ⇅ metric) and the count-0 `▾ Source`/`▾ Tree` folder rows are on screen
             from app startup, before any project is open, instead of only appearing with the
             first `set_sources`/`set_trees`; `_source_args`/`_tree_args` fall back to empty
             dicts, making startup look exactly like the state right after `Close Project`).
             Everything else is private: `_build_folder` constructs one
             folder's `QStandardItem` subtree — every child added via `appendRow` — before the
             folder item itself is attached to the model; attaching it first and adding children
             one at a time afterward is what makes the row-widget version slow, not
             `QStandardItemModel` itself. `_on_item_changed` is the
             rename-commit handler, gated by `_building` so a `refresh()` is never misread as
             the user renaming every row. `_on_context_menu` selects the clicked row (`QTreeView`'s
             own selection, so a right-click always shows the standard blue-ish highlight
             regardless of what was selected before) then emits `sig_context_menu_requested` —
             menu assembly itself stays in `RightPanel._show_load_menu`.
  loaded_tree.py - LoadedTreeView(QTreeView): the Loaded group's body (`QStandardItemModel`,
             5 columns: lock/eye/color-swatch/Name/value). See the "Loaded" bullet under
             right_panel.py above for the full behavior; this entry is just the file pointer
             (docs/loaded_panel_treeview_plan.md). Public API: `set_sources`/`set_trees` (replace
             the panel's data and rebuild), `set_metric_key`/`metric_key` (the ⇅ selection),
             `set_distance_available`/`metric_specs` (the ⇅ candidate list, falls back to `Prog.`
             if `C2C` was selected and disappears), `set_highlight(source_id, tree_id)` (external
             selection from Identify — never emits `sig_*_highlighted`), `edit_tree_name(tree_id)`
             (right-click "Rename"), `row_count()`, `refresh()` (rebuild now, preserving
             expand/selection/scroll state; also called once from `__init__` for the same
             startup-header reason as `ProjectTreeView` — safe there because the whole method is
             wrapped in `_syncing`, so wiring `selectionChanged` before it can't emit a stray
             `sig_*_highlighted`). Unlike `ProjectTreeView`, selection here drives the
             3D view, so `mousePressEvent` is overridden to run a 5-step check in a specific
             order — invalid index → folder row (toggle expand) → lock/eye/swatch column (handle
             the toggle, never call `super()`) → already-selected row (clear selection, no
             `super()`) → everything else (`super()`, i.e. normal Qt selection) — getting the
             folder check ahead of the column check matters because a spanned folder row's
             `indexAt` always reports column 0, which would otherwise be misread as the lock
             column. The header's sort indicator is pinned to the two sortable columns (Name /
             value): `QHeaderView` moves it to whichever section was clicked *before* emitting
             `sectionClicked` (Qt's `flipSortIndicator`, and `setSortIndicator` is non-virtual so
             subclassing can't intercept it), so `_on_header_clicked` calls
             `_apply_sort_indicator()` first for any non-sortable column — otherwise clicking the
             header's eye (全表示) leaves a sort arrow sitting on top of the eye icon, plainly
             visible once the icon dims to `#444` (docs/loaded_panel_sort_column_plan.md).
             `_FolderCountDelegate` is the only delegate (paints the folder's row count
             past `super().paint()`, since a spanned row can't show a second column). No
             `ProjectTreeView`/`LoadedTreeView` shared base class exists — the two views differ in
             column count/roles, what selection means, whether right-click selects, and whether a
             delegate/span is needed, so the ~40 shared lines (build-a-folder-then-insert-it,
             preserve state across a rebuild) weren't judged worth factoring out
             (docs/loaded_panel_treeview_plan.md §1.5).
  widgets.py - shared UI helpers (_ColorSwatch, _show_palette_popup, _load_icon, _load_svg_icon,
             _EyeToggle, _ClickableRow, _make_separator, _keep_cell_widgets_positioned,
             _group_check_state) used by both side panels and both tree views. _group_check_state
             is a pure function (no `QApplication`, covered by the pytest suite) that decides a
             group-header checkbox's tri-state from a list of row check states — added for the
             export dialog's group-header select-all/clear-all, now imported by
             `ui/select_pane.py: _GroupPane` (docs/export_select_header_plan_v02.md §4.5).
             `ui/adjacent_load_dialog.py` still keeps its own local `_group_check_state` (it needs
             to exclude already-loaded/disabled rows from the count,
             docs/adjacent_select_header_plan.md §6) rather than importing this one — the two were
             not unified. _show_palette_popup takes an optional `anchor_rect` (default `None` →
             `anchor.rect()`) so `ui/loaded_tree.py` can anchor the popup to a color-swatch cell's
             `visualRect(index)` instead of a whole owning widget
             (docs/loaded_panel_treeview_plan.md §4.5); its pre-existing caller
             `ui/adjacent_load_dialog.py` is unchanged. _load_svg_icon
             uses QSvgRenderer + CompositionMode_SourceIn to colorize Tabler SVG assets.
             _ClickableRow is the QWidget `right_panel._GroupHeader` is built on — clicking empty
             space in it (outside its child widgets, which consume their own clicks) fires the
             row's `clicked` signal. `_EyeToggle` is still used by `ui/loaded_table_dialog.py`'s
             per-row visibility cell (`ui/loaded_tree.py` draws its own lock/eye icons directly via
             `_load_icon`, not this widget). The former row-widget helpers for the old Loaded
             panel design (`_make_list_row`, `_InlineEditLabel`, `_ClickableLabel`,
             `_stretch_name_label`, `_LockToggle`, `_clear_layout`) were deleted once
             `ui/loaded_tree.py` replaced that design and `grep` found zero remaining references
             (docs/loaded_panel_treeview_plan.md §4.5). _keep_cell_widgets_positioned(table, col) connects a
             QTableWidget's header `sectionResized` signals to immediately reposition any
             `setCellWidget`-placed widget in `col` to its current `visualRect` — without it, real
             cell widgets (not `QTableWidgetItem`s) visibly lag behind an interactive column/row
             drag-resize and only snap into place once the drag ends, because `QTableView`'s own
             internal geometry update for cell/editor widgets is deferred via a 0ms `QTimer` that
             a continuous drag never lets fire until the drag stops. Its only current caller
             is `ui/loaded_table_dialog.py`'s eye-toggle column — `ui/advance_table_dialog.py`'s
             action column stopped using it once that column moved off `setCellWidget` onto
             `_ActionDelegate` (a delegate paints from the current `visualRect` on every call,
             so it always tracks a drag with no separate positioning code needed,
             docs/advance_open_speed_plan.md).
  new_project_dialog.py - NewProjectDialog: modal dialog (shown from LeftPanel's "New Project"
             button, docs/project_open_close_plan.md §11) built the same way as
             export_dialog.py (a static `get_new_project_folder(parent)` returns the chosen
             `Path` or `None` if cancelled — the dialog never touches the filesystem itself).
             A name `QLineEdit`, a read-only location `QLineEdit` (defaults to `Path.home()`)
             with a "Browse..." browse button, and a live "Will create: ..." preview label.
             `accept()` is overridden to validate the trimmed name via
             `core.project_store.is_valid_project_name` and re-prompt with a warning instead of
             closing on an invalid name. Replaced an earlier design where "New Project" was a
             single `QFileDialog.getExistingDirectory` call relying on the file dialog's own
             (easy-to-miss) "create new folder" button.
  select_pane.py - `GroupSpec` (dataclass: key/title/names/colors) + `_split_sizes` (pure
             function, `QSplitter.setSizes` initial-height rule — always an even split across
             panes, never below a pane's `floor`, no `QApplication`, covered by the pytest suite,
             docs/export_equal_split_plan.md) + `_GroupPane` (`QWidget`: a fixed header bar — tri-state
             `QCheckBox` + bold `QLabel`, styled like `loaded_tree._FOLDER_BG` — above an
             independent `QListView`/`QStandardItemModel`), used by `ui/export_dialog.py`
             (docs/export_select_header_plan_v02.md). The header bar is an ordinary widget in an
             ordinary layout, never a child floated over the list's viewport — since it isn't
             overlapping anything, "stick to scroll position" / "clip" / "forward the wheel" are
             layout consequences, not code to write (§2 of that doc; this replaced v01's floated,
             `setGeometry`-repositioned header, which rendered solid black — the exact cause was
             never pinned down, since the v02 redesign makes all four candidate causes moot at
             once, §2.1). One row = one `QStandardItem` (checkable + a cached-per-color swatch
             `QIcon` + text), not a per-row widget — same reasoning as `ui/loaded_tree.py`'s
             `_swatch_icon`, which `_GroupPane._swatch_icon` copies verbatim. Check state lives
             only in the model's `CheckStateRole` — no separate checkbox dict. The header
             checkbox is wired to `clicked` (not `stateChanged`/`toggled`), so `_sync_header`'s
             own `setCheckState` can never re-enter `_on_header_clicked`; clicking it is always a
             2-way toggle (select-all if any row is unchecked, else clear-all — no 3-state cycling)
             using `ui.widgets._group_check_state` (unmodified). `QStandardItemModel` re-emits a
             range `dataChanged` as one `itemChanged` **per row**, so `_syncing` must stay set
             until after that emit — dropping it earlier made the bulk toggle `O(n²)` (2.2s for
             1000 individuals, 52s for 5000); see `docs/export_select_all_speed_plan.md`.
             `align_header()` measures the
             row checkbox's actual x via `QStyle.SE_ItemViewItemCheckIndicator` (Fusion measures
             3px, but this is never hardcoded) and copies it into the header layout's left
             margin — must run from `showEvent`, since nothing is measurable before layout runs.
             `floor_height()` (header height + up to 3 rows) feeds `_split_sizes` as the
             per-pane minimum — the equal-split rule itself needs no per-pane content size, so
             there is no `ideal_height()` (docs/export_equal_split_plan.md). Collapsing a pane
             down to just its header needs two settings
             together, not one: `QSplitter.setChildrenCollapsible(False)` (else Qt stops at
             `minimumSizeHint`, never reaching the header-only state) and the pane's own
             `setMinimumHeight(header height)` (else Qt would let the pane vanish entirely,
             taking its bulk-check checkbox out of reach) — and the list view itself needs
             `setSizePolicy(Expanding, Ignored)` + `setMinimumHeight(0)`, or else a
             `QAbstractScrollArea`'s "at least one row" floor makes the list overlap the header
             once the pane is squeezed down that far (measured: header `(0,0,278,29)` vs. list
             `(0,15,278,14)` — an actually-hit bug, not a hypothetical one, §5 item 1 of that doc).
             `_GroupPane` also carries a `checkedCountChanged` signal and a `counts() -> (checked,
             total)` method, both feeding `ExportSelectionDialog`'s bottom selection-count label
             (below). The signal is emitted from the single choke point `_sync_header()` — reached
             by both an individual row's `itemChanged` and the header's own bulk toggle — so
             either kind of check change is reported with no separate wiring.
  export_dialog.py - ExportSelectionDialog: modal dialog (shown from LeftPanel's "Export LAS"
             button), rebuilt in docs/export_select_header_plan_v02.md onto a vertical
             `QSplitter` with one `ui.select_pane._GroupPane` per non-empty group (`Source` on
             top, `Tree` below — a pane simply isn't created for an empty group, so a
             source-only or tree-only project shows no splitter handle at all). This file is now
             just assembly and result-reading: constructing the two `GroupSpec`s, building the
             splitter, and on `showEvent` (guarded by `self._laid_out` so a second `showEvent`,
             e.g. from a minimize/restore cycle, can't stomp on a split the user already dragged)
             calling each pane's `align_header()` and choosing the initial `QSplitter.setSizes`
             — either the remembered split from `_split_sizes_memo` (a class variable, so it
             survives across dialog opens within the same run but never persists to disk, same
             session-only convention as `AdjacentLoadDialog`'s distance spinbox default) or a
             fresh `_split_sizes(...)` computation. `splitterMoved` is connected exactly once, in
             `__init__` (connecting it inside `showEvent` would stack a new connection on every
             show). `selected_source_ids`/`selected_tree_ids`/`get_selected_ids` keep the exact
             same signature and return shape as before the rewrite — `main.py._on_export_points`
             needed zero changes. Superseded from this file entirely: `_sticky_positions`,
             `_add_group_header`, `_make_row`, `_checkboxes_of`, `_on_row_toggled`,
             `_sync_group_headers`, `_reposition_headers`, `eventFilter`, and the `QScrollArea`/
             `_section_label`/`_ColorSwatch` imports — all v01 machinery for floating and
             repositioning a header over a shared scroll area, made unnecessary once each group
             got its own non-overlapping header + list (see the `select_pane.py` entry above).
             A `QLabel` between the splitter and the `QDialogButtonBox` shows the live selection
             count (e.g. `Source: 3/14   Tree: 40/40`, one segment per existing pane), refreshed
             by `_update_count_label` on each pane's `checkedCountChanged` and once up front in
             `__init__` for the initial (all-checked) state. The text itself comes from
             `_format_selection_count`, a pure function (no `QApplication`, covered by the pytest
             suite) taking `[(label, checked, total), ...]` in display order.
  adjacent_load_dialog.py - AdjacentLoadDialog: modal dialog (shown from the project panel's
             row context menu, "Load Neighbors...") built the same way as
             export_dialog.py (QDialog + QScrollArea + QCheckBox rows, a static get_selection).
             A QDoubleSpinBox sets the detection distance (session-only default 5.0m, never
             persisted); nothing is searched and Apply stays disabled until "Search" is pressed,
             and changing the distance discards the current list and disables Apply again (so a
             stale list can never be Applied against a new distance). Search calls
             core.adjacency.find_adjacent synchronously (bbox-only, so no _show_busy). Already-
             loaded rows show disabled/unchecked with "Loaded" instead of a distance.
             A source row whose unclassified pool would come up empty
             (`core.adjacency.source_remaining_points(entry) == 0`) gets the exact same
             disabled/unchecked treatment, with "Empty" instead of a distance
             (docs/adjacent_skip_empty_plan.md §1) — the row still appears (§2.4: knowing "it's
             there but empty" beats disappearing candidates that would otherwise send the user
             hunting for a wrong bbox gap), it just can't be checked. This applies to every
             source row regardless of `reason` (adjacent/parent/origin alike) and never touches
             individuals. Both conditions are decided by one module function,
             `_row_block_reason(loaded, remaining)` (loaded wins over remaining==0; `remaining`
             is `None` for individual rows and must not be conflated with `0`), tested by
             tests/test_adjacent_row_block.py the same way `_group_check_state` is. `core.
             tree_store`/`core.project_store` and `find_adjacent` itself are untouched by this —
             it's a read of the already-cached `n_points`/`n_assigned`, nothing new to compute or
             persist. The bottom row shows a live memory estimate (28 B/pt unclassified, 30 B/pt
             individual, matching TreeStore's pool dtypes, now imported from core.object_table)
             that turns red above 2 GB without blocking.
             Bulk selection is a group-header checkbox per Source/Tree section (no more
             全選択/全解除 buttons, docs/adjacent_select_header_plan.md) — it's built by
             `_make_group_header`, which passes a `QCheckBox` as `_section_label`'s `leading`
             argument so it lines up with the row checkboxes below it. The header is tri-state
             (☑/■/☐, `_group_check_state`, a QApplication-free module function covered by
             tests/test_adjacent_group_check.py) and clicking it (`clicked`, not
             `stateChanged`/`toggled`, so a programmatic `setCheckState` from
             `_sync_group_headers` never re-enters the handler) is always a 2-way toggle over
             that group's *enabled* rows only — select-all if any is unchecked, else
             clear-all — never left sitting on ■. Already-loaded rows, and now also
             Empty source rows, are excluded from both the toggle and the tri-state count
             (both are disabled the same way, so `isEnabled()` filtering in
             `_sync_group_headers`/`_update_memory_estimate` catches both with no new code,
             docs/adjacent_skip_empty_plan.md §3.2); a group with no enabled row disables its
             header checkbox entirely instead of leaving a dead ☑/☐.
             Returns (source_ids, tree_ids, distance) or None if cancelled.
  advance_table_dialog.py - AdvanceTableDialog: modal dialog (shown from the project panel
             header's Advance button (the `ti-table.svg` icon), docs/advance_table_plan.md) listing every source/
             individual in two `QTabWidget` tabs (each a `QTableWidget`, tab title carries the
             row count). Row data comes from `core.object_table.build_source_rows`/
             `build_tree_rows` (catalog-only, no .npy reads, so unloaded rows render with the
             same fields as loaded ones); load state and dirty flags are read live from
             `TreeStore` since those aren't catalog state. Displayed columns are a curated
             subset of `SourceRow`/`TreeRow` — `source_id`/`tree_id` and `ref` (identifiers,
             not day-to-day info) and Source's `n_trees` (a re-statement of the Tree tab's row
             count) are left out; bbox edge lengths are headed `ΔX(m)`/`ΔY(m)`/`ΔZ(m)` and bbox
             center coordinates are headed plain `X`/`Y` so the two kinds of "position" numbers
             aren't confused. `core.object_table` itself still returns every field (`ref`
             included) — only the dialog's column list was trimmed. Numeric columns use
             `_NumItem` (keeps the raw value alongside the formatted text) so sorting by
             Points/Memory/X etc. is numeric, not lexicographic (`format_point_count`'s "5.2M pt"
             would sort wrong as a string). Both tables get a `_TABLE_STYLE` stylesheet (dark
             background/alternate-row/header colors matching the app's `#2d2d2d`/`#333` tones)
             since `QTableWidget`'s default alternating-row palette is light and unreadable
             against the app's dark theme. Each row's rightmost cell holds two buttons
             (Load/Unload, Adjacent...), drawn by `_ActionDelegate` (a `QStyledItemDelegate`
             set on the `Actions` column via `setItemDelegateForColumn`) instead of real
             `setCellWidget` widgets — building one row's-worth of real `QPushButton`s per
             row made the dialog's construction time scale with row count (individuals
             2000 → ~1.5s), since `main.py`'s app-wide `QPushButton` stylesheet rule gets
             resolved for every one of them; a delegate only paints visible rows, so
             construction no longer scales with row count (docs/advance_open_speed_plan.md).
             `_ActionDelegate` takes its button list as `list[_ActionSpec]` (icon/tooltip/
             on_click, each a function of the cell's `QModelIndex` so it can vary with the
             row's state) rather than a hardcoded pair, and its icons come from the module
             function `_action_icon(filename)` (a plain dict cache, not a per-dialog-class
             cache) — both changes exist so `ui/loaded_table_dialog.py`'s 1-button unload
             column can share this exact delegate instead of re-implementing hover/press/
             tooltip hit-testing (docs/loaded_advance_unload_button_plan.md §4.1). This
             dialog's own `_make_action_delegate` builds the 2-button (load/unload, adjacent)
             spec list unchanged in appearance/behavior. The cell carries no widget at all —
             `_IdentItem` (a plain `QTableWidgetItem`
             subclass) holds `(kind, ident)` in `_IDENT_ROLE = Qt.UserRole + 2` and the
             loaded flag in `_LOADED_ROLE = Qt.UserRole + 3`, so identity is bound to the
             item (moves with it on sort) rather than to a per-row closure. Because the
             action column now has real items, clicking its header sorts by `ident` ascending
             (`_IdentItem.__lt__`) — previously a no-op since the cell had no item at all.
             The delegate paints its own background/border/hover/pressed colors from
             `_BTN_*` module constants copied from `main.py`'s `_setup_ui` stylesheet (a
             delegate's `paint` isn't reached by Qt stylesheets, so the two must be kept in
             sync by hand) and hit-tests clicks itself (`editorEvent` swallows
             `MouseButtonPress`/`MouseButtonRelease` inside a button's rect so the row isn't
             also selected), and shows per-button tooltips via `helpEvent`. Row height is no
             longer `resizeRowsToContents()` (also O(rows)) but `_freeze_row_height`, which
             measures only row 0 and applies that height to every row via
             `QHeaderView.Fixed` + `setDefaultSectionSize`; column width still uses
             `resizeColumnsToContents()` but with `setResizeContentsPrecision(50)` so it only
             scans the first 50 rows instead of Qt's default 1000. The dialog never
             loads/unloads anything itself — it emits `sig_load_requested(kind, ident, load)`
             / `sig_adjacent_load_requested(kind, ident)`, which `MistApp._on_advance_requested`
             wires to the existing `_on_object_load_requested` → `_on_source_load_requested`/
             `_on_tree_load_requested` and `_on_adjacent_load_requested` handlers (that
             handler also wraps the dialog's construction itself in `_show_busy("Collecting...")`,
             since building it is what's slow, docs/advance_open_speed_plan.md §6.7). Those
             signals are direct connections (synchronous), so by the time `emit()` returns
             the load and `_after_load_change` have already happened; `_refresh_states` then
             only repaints the ●/Unsaved columns and rewrites the action items' `_LOADED_ROLE`
             (the delegate picks the icon on the next paint) — it never rebuilds rows, so
             sort order and scroll position survive a load/unload done from inside the dialog.
             A search bar (`docs/advance_search_plan.md`) sits **once, above the `QTabWidget`**
             and applies to both tabs at once (typing filters Source and Tree simultaneously).
             It delegates matching to `core.text_match.matches_query` (NFKC normalization +
             casefold, whitespace-split AND across tokens) and only ever calls `setRowHidden` —
             rows are never rebuilt, so sort order/scroll position/the action items' identity
             survive a search like a sort does. The `Name` cell carries the catalog's raw name
             (extension included for Source) in `_RAW_NAME_ROLE = Qt.UserRole + 1` (not plain
             `UserRole`, since `loaded_table_dialog.py` already uses that role on its own `Name`
             cell for `ident`) so a Source row matches even when searched by its `.las`/`.laz`
             extension despite the cell displaying only the `stem`. Because `setRowHidden`
             targets row numbers, not cell identity, a header-click sort leaves the hidden flags
             pinned to the old rows; both tables' `sortIndicatorChanged` is connected to
             re-apply the filter after every sort so hidden rows always track the searched-for
             names. Hit counts show in the tab labels (`Source (12/57)` while filtering,
             `Source (57)` at an empty query); `_refresh_states` still never touches the filter,
             since a load/unload doesn't change any name. The `Close` button has
             `setAutoDefault(False)`/`setDefault(False)` so pressing Enter in the search field
             doesn't close the dialog (Qt would otherwise route Enter to it as the implicit
             default button).
  loaded_table_dialog.py - LoadedTableDialog: modal dialog (shown from the Loaded group
             header's Advance button (the `ti-table.svg` icon), docs/loaded_advance_table_plan.md), listing the
             currently-loaded sources/individuals in two `QTabWidget` tabs. Row data comes from
             `core.object_table.build_loaded_rows`, which measures `TreeStore.loaded_sources`/
             `loaded_trees`' `xyz` directly (never the catalog's cached bbox, never a `.npy`
             read), so an unsaved edit (e.g. a fresh `create_tree`) shows up immediately while
             the same object's row in `advance_table_dialog.py` still shows the last-saved
             catalog values — that divergence is deliberate, a visible cue that a save is
             pending (§1.1). The constructor takes no `TreeStore`, only pre-computed
             `LoadedRow` lists and a copy of the visibility dicts — `MistApp.
             _on_loaded_advance_requested` builds them inside a `_show_busy("Collecting...")` since
             measuring several loaded pools' min/max can approach a second. Columns are
             `["", "Name", "Points", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "C2C (m)", "Actions"]` —
             narrower than `advance_table_dialog.py`'s (still no locking/color here), except
             for the trailing `Actions` column added in docs/loaded_advance_unload_button_plan.md;
             `_NumItem`/`_TABLE_STYLE`/`_ActionDelegate`/`_ActionSpec`/`_IdentItem`/
             `_action_icon` are all imported from `ui.advance_table_dialog`, not redefined —
             the `Actions` column's single Unload button reuses the exact delegate the
             project-side Advance table's 2-button column uses, just with a 1-item
             `list[_ActionSpec]`. Row actions are the `ui.widgets._EyeToggle` cell (closures
             bound by `source_id`/`tree_id`, not row index, since sorting moves rows) and
             that `Actions` column's Unload button. Eye toggling never flips visibility
             itself — it emits `sig_visibility_requested(kind, ident, visible)`, which
             `MistApp._on_object_visibility_requested` routes to the existing
             `_on_source_visibility`/`_on_tree_visibility` (left unmodified) and then, unlike
             those handlers' own callers, rebuilds the right panel so its eye toggles stay in
             sync with the table. Unlike the eye, the unload button's outcome (did the object
             actually unload) can't be discovered by the caller after the fact without a
             second store query, so it's wired through a **constructor-required callback**
             `unload_fn(kind, ident) -> bool` (`MistApp._on_loaded_unload_requested`) rather
             than a signal — the same reasoning as `distance_fn` below. `_on_unload_clicked`
             only removes the row (`_remove_row`, keyed by the `Name` cell's `Qt.UserRole`,
             never row index) when `unload_fn` returns `True`; a dirty individual's rejected
             unload leaves the row in place with no dialog-side error handling (`main.py`'s
             existing warning dialog already fired). Removing a row also invalidates any C2C
             result (`_clear_c2c`, mirroring `MistApp._invalidate_c2c`'s "pool changed ⇒ drop
             the distance" rule) and rebuilds the C2C target combo (`_rebuild_c2c_combo`,
             shared by the initial `_make_c2c_bar` build and every post-unload rebuild so the
             "disable below 2 loaded objects" rule lives in one place). The constructor's
             previously-local `tabs` is now `self._tabs` and tab labels are set via
             `_update_tab_labels()` (called on init and after every row removal) since the
             row count they display now changes during the dialog's lifetime — this dialog
             never auto-closes at 0 rows (docs/loaded_advance_unload_button_plan.md §1/§6).
             Columns actually carry a trailing `C2C (m)` (`_COLUMNS`/`_DIST_COL`) for C2C
             (cloud-to-cloud shortest distance, docs/c2c_distance_plan.md) — a bar between the
             tabs and the summary label (built by `_make_c2c_bar`, shown only when the
             constructor's optional `distance_fn` is passed) lets the user pick a loaded
             source/individual as the target and press "Compute"; `_on_c2c_clicked` calls
             `distance_fn(kind, ident)` — a plain callback, not a signal, since a signal can't
             return the resulting `dict` — and `_apply_c2c_results` writes it into `C2C (m)`
             for both tabs (target row shown as "Target" via `_NumItem("Target", -math.inf)`, an
             empty-pool result as "—" via `_NumItem("—", math.inf)`) before re-sorting ascending.
             Row identity for that write-back comes from `Qt.UserRole` on the `Name` cell, not
             the row index, since a prior sort may have moved rows — the same reason the eye
             cell's closures bind by id. `distance_fn` is still not `TreeStore` — the dialog
             stays state-free, calling out to `MistApp._compute_c2c_distances`, which builds the
             actual `others` dict from `TreeStore.loaded_sources`/`loaded_trees` and calls
             `core.cloud_distance.min_distance_to_many` inside a `_show_busy` (opened before the
             KD-tree is built, since building it over a multi-million-point source can itself
             take seconds) that advances a `(done/total)` label via the `on_progress` callback.
             `_compute_c2c_distances`'s return value is also stashed into `MistApp._c2c_results`/
             `_c2c_target` (finally-block-safe: the `try`'s `return` was moved so the stash
             happens after `busy.close()` but before returning) — this is how the same result
             also reaches the Loaded panel's `⇅` `C2C` candidate described above, with no
             new signal (docs/c2c_panel_metric_plan.md §2.1). `_on_loaded_advance_requested`
             refreshes both right-panel halves right after `dlg.exec_()` returns, only if a
             result was stashed — never while the modal is still up.
  scene.py - PointCloudScene: Vispy SceneCanvas wrapper, polygon-selection & camera-center-pick
             mouse handling, world-to-screen projection, rotation-pivot gizmo, and the
             height-clip preview planes. set_layer caches each layer's (xyz, color, size) and
             skips re-uploading identical data. `SceneCanvas(bgcolor=...)` uses
             `core.format_utils.SCENE_BG_RGB` rather than its own hex literal, so
             `format_utils.dim_color`'s default target background always matches what's actually
             behind the points. `attach_bottom_overlay(widget, margin=16)` / `place_bottom_overlay()`
             (docs/height_clip_bottom_bar_plan.md §5.4) are how the Height Clip bar
             (`ui/height_clip_bar.py: HeightClipBar`) gets bottom-center-docked onto the 3D view:
             `attach_bottom_overlay` reparents the widget onto `canvas.native` (the same "Qt child
             widget stacked on the QOpenGLWidget" trick `_pick_label` already used) and installs a
             `_BottomOverlayPlacer` (a small `QObject` `eventFilter` watching the host's
             `Resize`/`Show` events) that repositions it via `core.format_utils.
             overlay_bottom_rect` on every resize — the placer is kept as an instance attribute
             since an unreferenced `QObject` would have its filter silently dropped.
             `place_bottom_overlay()` lets `main.py` force a reposition right after showing the
             bar (entering Edit), without waiting for a resize event. `begin_overlay_interaction()`/
             `end_overlay_interaction()` (docs/height_clip_slider_perf_plan.md §4.1) are the public
             entry point for the bottom bar's own continuous operation (dragging the height-clip
             Z slider) to hold the "operation-in-progress LOD" the same way camera drag/wheel/pivot
             animation do — the bar is a Qt child of `canvas.native`, so its mouse events never
             reach vispy's `mouse_press`/`mouse_release`/`mouse_wheel`, and without an explicit
             call `_enter_lod`/`_exit_lod` would never see it. `MistApp._on_height_interaction_toggled`
             (wired from `LeftPanel.sig_height_interaction_toggled`, itself relaying
             `HeightClipBar.sig_interaction_started`/`sig_interaction_finished`) is the only caller.
             `flush_to_screen()` (synchronous `repaint()`) and `request_update()` (`canvas.update()`,
             async) are deliberately two different methods, not one with a flag: `flush_to_screen()`
             exists only for paths covered by a progress dialog that must show the finished frame
             before the dialog closes (`_redraw()`'s normal path, `docs/load_progress_plan.md`);
             every other redraw path (`_redraw_height_edit()`'s commit, `_on_stride_settle()`) has
             no such dialog and uses `request_update()` so it never blocks the UI thread waiting for
             `paintGL` (docs/height_clip_slider_perf_plan.md §2.6/§4.4.3).
tests/    - pytest suite for core/ (no GUI). conftest.py builds a small synthetic v3 project
            on disk; test_project_store.py covers core/project_store.py in isolation (catalog
            round-trips, generation commit, garbage collection, check_refs) without touching
            TreeStore; test_tree_store.py covers the two-pool model plus TreeStore's own
            save/open/rename generational behavior; test_tree_store_height_edit.py covers
            TreeStore.visible_indices_ignoring_height() (the height_range-ignoring candidate set
            Height Clip's Edit-mode redraw uses to show out-of-range points dimmed): unaffected
            by height_range, excludes eye-off pools and Hidden rows, the `_novh_cache` `is`-identity
            cache hit, and no stale results surviving an unload (docs/height_clip_bottom_bar_plan.md
            §4.3/§5.6); test_atomic_write.py covers the per-target
            write discipline (§5.3: npy written straight to its final path, revs/project.json
            replaced via tmp+fsync+os.replace); test_npy_io.py covers raw/data path resolution
            and dtypes; test_las_import.py covers import_las_to_npy (including the raw/
            orphan-reclaim rule, §10.1); test_format_utils.py covers the format_utils.py
            helpers, including the Height Clip bottom-bar coordinate math (slider_x_at/
            slider_value_at round-trip, nearest_handle tie-breaking on overlap, clamp_handles,
            dim_color moving each channel toward the background, overlay_bottom_rect's
            centering/margin/width clamping, and format_height_range);
            test_adjacency.py covers core/adjacency.py's bbox-only adjacency search;
            test_object_table.py covers core/object_table.py's row-building functions
            (sort order, unclassified%/est_bytes formulas, main-source tie-breaking, empty
            catalogs) with hand-built Catalog/SourceEntry/TreeEntry, no disk or TreeStore;
            test_cloud_distance.py covers core/cloud_distance.py's exact-result subsampling
            algorithm (brute-force cross-check, a case engineered so the true nearest point is
            excluded from the subsample yet still recovered, empty-pool/empty-target handling,
            arbitrary key types, on_progress call count) with small hand-built ndarrays, no disk.
```

### Lazy loading (two pools)

Point clouds are **not** all resident. Opening a project reads only `project.json` and the current
generation's catalog (`revs/<rev>.json`); the 3D view starts empty and each source/individual is
loaded on demand (docs/data_structure.md §6). A point lives in exactly one of two pools, and the
pools never intersect (invariant 11):

- **unclassified pool**, per source — `TreeStore.loaded_sources[sid] = SourcePool(xyz, local_id)`,
  holding only the points whose `assignment == 0`
- **individual pool**, per individual — `TreeStore.loaded_trees[tid] = TreePool(xyz, source_id,
  local_id)`, i.e. `data/trees/<tid>/<ref>/`'s three arrays as-is

There is no in-memory `assignment` array: pool membership *is* the assignment. Each pool carries
the `local_id` (and the individual pool also the `source_id`) needed to write the assignment back
on save, which is why **an individual can be re-segmented without its source being loaded**.

Everything that spans both pools is keyed by a **PoolKey** — `("src", source_id)` or
`("tree", tree_id)` — including `self._selected` in `main.py`, `visible_indices`,
`selectable_indices`, `clip_mask` and the clip history. `tree_store.layer_id(key)` maps a
PoolKey to the scene layer name (`"src:1"` / `"tree:12"`), so the layer naming is unchanged.

- **Load a source** (`TreeStore.load_source`) — reads the current generation's `assignment.npy`
  (via `project_store.load_source_assignment`), applies any unsaved `pending` for that source
  (otherwise points already moved to an individual would reappear as unclassified and break
  invariant 11), takes `== 0` as `local_id`, and gathers those rows out of `raw/sources/<sid>/
  xyz.npy` via `mmap_mode="r"` in 1M-row chunks, so the whole file is read from disk but only the
  unclassified points stay in RAM.
- **Load an individual** (`load_tree`) — reads the current generation's `data/trees/<tid>/<ref>/
  {xyz,source_id,local_id}.npy` (via `project_store.load_tree_arrays`).
- **Unload** — drops the pool, its `clip_mask` entry and the clip history. Under auto-save a
  source is never unloaded with unsaved `pending` (the only operation that creates `pending`,
  `create_tree`, saves immediately), so `_on_source_load_requested` no longer shows a confirmation
  before unloading a source. `TreeStore.unload_tree` still raises `ValueError` on a **dirty**
  individual (the individual pool is the only copy of that change, docs §11.5) and
  `_on_tree_load_requested` still catches it and shows a "save first" dialog — kept as a defensive
  guard even though auto-save means it shouldn't be reachable in normal use.
- Load/unload requests come from the right panel's **Project** group row context menu
  (`sig_source_load_requested` / `sig_tree_load_requested`, both `(id, load: bool)`) — see
  "right_panel.py" above. The **Loaded** group's rows now offer the same menu too (right-click
  → "Unload" / "Load Neighbors..."), reusing `_show_load_menu` with `loaded=True` via
  `_on_loaded_row_context_menu` — it emits the identical `sig_source_load_requested(id, False)` /
  `sig_tree_load_requested(id, False)`, so `main.py` needs no separate slot for it
  (docs/unload_plan.md §4.1/§4.3). Right-clicking a Loaded row never changes its highlight
  (that highlight is tied to the 3D-view recolor and Identify, unlike the Project panel's
  purely-cosmetic right-click highlight).
- The same row context menu also offers **"Load Neighbors..."** (shown even on an
  already-loaded row, since it's additive) — `sig_adjacent_load_requested(kind, ident)` →
  `MistApp._on_adjacent_load_requested` → `AdjacentLoadDialog.get_selection` (see
  "adjacent_load_dialog.py" above), which lets the user pick from `core.adjacency.find_adjacent`'s
  bbox-only candidates and returns the chosen source/tree ids. The handler then calls
  `TreeStore.load_source`/`load_tree` once per id — **plain repeats of the existing single-object
  load path**, nothing new on the `TreeStore`/`project_store` side (docs/adjacent_load_plan.md).
  Loading is additive (nothing already loaded is ever unloaded); one failure doesn't stop the
  rest — failures are collected and shown in a single `QMessageBox.warning` at the end, then the
  usual `_after_load_change` runs once for the whole batch.
- The Loaded group's **"Unload All"** button (icon-left, 16px `assets/download-x.svg` — a
  hand-drawn icon, not Tabler: their `download` tray with the arrow swapped for an ×;
  `sig_unload_all_requested`, disabled when
  nothing is loaded) → `MistApp._on_unload_all_requested`: confirms once with a count-bearing
  `QMessageBox.question` (default Cancel), then unloads every loaded source, then every loaded
  individual (`unload_source` never fails; a dirty individual's `unload_tree` `ValueError` is
  collected by name and the rest keep going), then calls `_after_load_change` exactly once and
  shows one status message (naming how many were skipped as unsaved, if any). Both loaded-id
  lists are copied with `list(...)` before iterating, since `unload_*` mutates
  `loaded_sources`/`loaded_trees` in place (docs/unload_plan.md §4.4).
- An individual row's context menu (in both the Project and Loaded groups) additionally
  carries **"Return to Unassigned"** after a separator at the end — see "Individual (tree) creation flow"
  below for the full un-assign flow (docs/unassign_tree_plan.md). It is never shown on a source
  row.

Loading or unloading changes pool row numbers, so `MistApp._after_load_change` clears the
selection, refreshes both lists, and resets the camera only when the first pool is loaded into an
otherwise empty scene — including after "Unload All", which never resets the camera since it
never goes from empty to non-empty.

### Project persistence

A project folder is a **generational, reference-based store** (json_version: 3,
`docs/data_structure_v3.md` — the sole source of truth for everything under this heading;
`docs/data_structure.md` v2 no longer describes the disk layout, see the note at its top):

```
<project_folder>/
├── project.json                 {json_version:3, rev, prev_rev}  ← the ONLY mutable file
├── raw/
│   └── sources/0001/xyz.npy     (N,3) float64  immutable, fixed at import, never versioned
├── revs/
│   ├── 000012-a3f1.json         catalog for generation 000012-a3f1 — immutable once written
│   └── 000011-7b09.json         the previous generation's catalog (kept alongside the current one)
└── data/
    ├── sources/0001/000012-a3f1/assignment.npy     (N,) int32
    └── trees/0007/000005-2b7c/{xyz,source_id,local_id}.npy
```

- `project.json` holds nothing but a pointer (`rev` = current generation, `prev_rev` = the one
  before it) and is the **only file ever replaced in place**; every other path is written once
  under a brand-new name and never touched again.
- `raw/sources/<sid>/xyz.npy` is the immutable source coordinates from import — it has no
  version directory, because it never changes.
- `revs/<rev>.json` is a **catalog**: the complete state of one generation (every source and
  every individual, including the ones untouched that generation — not a diff). It carries
  `next_source_id`/`next_tree_id` and, per source/individual, a `ref` field pointing at which
  generation's version of that object's data to use.
- `data/sources/<sid>/<ref>/assignment.npy` and `data/trees/<tid>/<ref>/{xyz,source_id,
  local_id}.npy` are per-object, per-generation versions — `<ref>` is the rev id of the
  generation that *wrote* that version, not necessarily the current one. An object that hasn't
  changed in a while keeps pointing at an old `<ref>`; the current catalog just carries its
  `ref` forward unchanged (v3 §4.4).
- **Only two generations are kept on disk at a time** (the current `rev` and `prev_rev`);
  garbage collection deletes everything else (see "Generational commit"). `raw/` is the one
  exception — orphaned `raw/sources/<sid>/` directories (no catalog references them) are never
  auto-deleted, only reported, since re-creating them means re-importing the original LAS.
- **Colors and view_state (visibility/lock/clip) are still not persisted** — they are reassigned
  from `PALETTE_COLORS` and default flags on every open (v3 §4.2).

**Old-format projects are not supported.** `project_store.load_pointer` raises
`UnsupportedProjectVersionError` when `json_version` is missing or is `2` (or any value other
than `3`), and `_open_project` shows an error dialog and aborts (v3 §8). There is no migration
path from v2 or v1.

Directory spelling is lowercase (`raw/sources`, `data/sources`, `data/trees`).
Projects created before this change use `Sources` / `Trees`; they are read and
written in place, never renamed — `project_store._pool_dir` falls back to the
uppercase name when the lowercase one is absent, and reads, writes and garbage
collection all share that single decision. New directories are always lowercase.

- "Open Project" → `MistApp._on_open_project` picks a folder, refuses it (with a warning dialog,
  no writes) unless `project_store.looks_like_project` says it already is one, then closes
  whatever's currently open (`_close_current_project`) and calls `_open_project(folder)` →
  `TreeStore.open(folder)`, which reads `project.json` (the pointer) then `revs/<rev>.json` (the
  catalog) — **no point data is read and nothing is loaded**, the lists fill from the catalog and
  the 3D view stays empty until something is loaded (v3 §6.1). `TreeStore.open` then runs
  `project_store.check_refs` (see "Validation") and, on success, a garbage-collection pass before
  returning. Two error cases route to their own recovery dialogs in `main.py` (see "Validation").
- "New Project" → `MistApp._on_new_project` opens `NewProjectDialog.get_new_project_folder`
  (name field + browsable location field, see "ui/" below) to get a target `Path`, refuses it if
  `looks_like_project` is already true (open it with "Open Project" instead — there is no
  overwrite path), and — only when the target already exists — confirms first if it isn't empty
  (nothing existing is deleted, only `project.json`/`revs/` get added); when the target doesn't
  exist yet (the common case) `_on_new_project` creates it itself (`folder.mkdir(parents=True)`,
  wrapped in `try/except OSError`) rather than requiring the user to pre-create an empty folder.
  It then closes whatever's currently open and calls `_open_project(folder, created=True)`. The
  empty-first-generation commit itself happens inside `TreeStore.open`'s "no catalog at all"
  branch, same as before — `_on_new_project` only gates which folders reach it and creates the
  folder (docs/project_open_close_plan.md §11).
- "Close Project" → `MistApp._on_close_project` → `_close_current_project()`: confirms only if
  something is loaded, saves first if there are unsaved changes (aborts without closing if the
  save fails), then resets `MistApp` to exactly its `__init__` state — a fresh `TreeStore()`,
  `project_folder = None`, selection/highlight/pick-mode state cleared — and calls
  `PointCloudScene.discard_all_layers()` (not `clear_all_layers()`) so the point arrays are
  actually released, not just hidden (see "Layers" below). `New Project` and `Open Project` both
  route through this same method before opening anything new, so re-opening never leaves stale
  pool references behind (docs/project_open_close_plan.md).
- "Import LAS" → `MistApp._on_import_las` requires `self.project_folder`, then delegates the
  whole batch to `TreeStore.import_las_files(paths, on_file, on_progress)` (v3 §10.1), which:
  allocates **one** rev id for the whole batch; for each file, writes
  `raw/sources/<sid>/xyz.npy` via `open_memmap` streamed straight from laspy's `chunk_iterator`
  (peak RAM = one chunk) plus a zeroed `data/sources/<sid>/<rev>/assignment.npy`, and registers
  it via `TreeStore.add_source`; then writes the new catalog and replaces `project.json` in one
  commit. **The import always finishes unloaded** — the new rows appear in the list, nothing
  appears in the 3D view. If any file fails, nothing was ever committed (writes never touch an
  existing path, so there's nothing to roll back) and `TreeStore` restores its own in-memory
  `meta` to the pre-import state before re-raising. Before any of that, `import_las_files`
  rejects the whole batch if any input would collide on name with an existing source or with
  another file in the same batch — the comparison key drops the extension and ignores case
  (`core.tree_store.source_name_key`; `a.las`/`a.laz`/`A.LAS` all collide), raising
  `DuplicateSourceNameError` before the rev is even allocated
  (docs/duplicate_source_plan.md). `MistApp._on_import_las` runs the same check
  (`find_duplicate_sources`) before showing the progress dialog, so a rejected import never
  flashes one.
- Saving is automatic, not a button — `MistApp._on_create_tree` calls `TreeStore.save() ->
  bool` (v3 §5.2) right after `TreeStore.create_tree`, reusing the same busy dialog (relabeled
  to "Saving...") rather than opening a second modal. A save failure shows `QMessageBox.critical`
  and returns; `pending`/`dirty_trees` stay in memory and are retried on the next edit that
  triggers a save — there is no separate retry mechanism. `save()` returns `False` and writes
  nothing at all if there are no unsaved changes (`pending`/`dirty_trees` both empty) — no new
  generation is created for a no-op save, though in practice `_on_create_tree` always has
  something to save. Otherwise, in order:
  1. every `tid` in `dirty_trees` → `project_store.write_tree_arrays` writes all three files
     fresh under `data/trees/<tid>/<new_rev>/` (an individual is only ever edited while loaded,
     so memory holds all of its points, v2 §7.1)
  2. every source in `pending` → read the *current* version's `assignment.npy`, scatter the
     recorded `(local_id array, tree_id)` edits into a copy, write it fresh under
     `data/sources/<sid>/<new_rev>/assignment.npy` via `write_source_assignment`; `n_assigned`
     is recomputed from the written array. **This works for sources that are not loaded**
     (v2 §7.2) since the edits are keyed by `source_id`/`local_id`, not by pool membership
  3. build the new catalog (untouched objects' `ref` carried forward unchanged) and commit it —
     `commit_catalog` writes `revs/<new_rev>.json` then replaces `project.json`, the single
     commit point — then clear `pending`/`dirty_trees` and run garbage collection

  **Nothing existing is ever overwritten**, so a crash before the `project.json` replace leaves
  the disk completely unchanged; whatever was written under the new rev id is just an
  unreferenced orphan that the next garbage-collection pass clears.

  Renaming an individual (`TreeStore.rename_tree`) commits a new generation on the spot **only
  when there are no unsaved changes** (writing just the catalog — zero data written, since every
  `ref` carries forward unchanged); otherwise the rename rides along with the next save, so the
  catalog can never get ahead of the npy files (v3 §5.6). Under auto-save,
  `has_unsaved_changes()` is always false between edits, so a rename always commits immediately.

### Generational commit (v3 §3, §5)

v2 used a manifest-staged multi-file commit to work around `os.replace` only being atomic per
file. v3 doesn't need that anymore, because **a save or import never replaces an existing file at
all** — everything new is written under a name nobody has ever pointed at yet, so there is nothing
to stage or roll forward/back:

- Every write gets a fresh **rev id** — `<parent's 6-digit sequence + 1>-<random 4 hex digits>`
  (`project_store.new_rev_id`). The sequence makes ordering obvious; the random suffix exists
  specifically so that a crashed generation's leftover files (which reuse the same sequence
  number on retry, since the pointer never advanced) can never collide with the retry's files —
  the two are always different names.
- Object data (`raw/`, `data/sources/*/*/assignment.npy`, `data/trees/*/*/*.npy`) is written
  straight to its final path and fsynced — no temp-file dance, because the path is brand new and
  nothing references it yet.
- `revs/<rev>.json` and `project.json` *do* go through "temp file → fsync → `os.replace`", since
  they're read back later (`project.json` always; `revs/<rev>.json` when reconstructing a lost
  pointer, v3 §6.3) and must never be observed half-written.
- **The commit point is exactly one `os.replace` — the `project.json` pointer swap**
  (`project_store.commit_catalog` → `write_pointer`). Everything before that point is invisible
  (nothing references it yet); everything after is the new current generation. There is no
  intermediate state to recover from, so v3 has no rollback/roll-forward machinery at all.
- **Garbage collection** (`project_store.collect_garbage`, called after every save/import/rename
  and on every open) deletes whatever the current and previous catalogs' `sources[*].ref` /
  `trees[*].ref` don't reference: stale `revs/*.json`, stale `data/sources/*/*/` and
  `data/trees/*/*/` version directories, and entire `data/` object directories for
  source/tree ids that have dropped out of both catalogs. It never touches `raw/` — an orphaned
  `raw/sources/<sid>/` is only ever reported (`TreeStore.orphan_raw_source_ids`, surfaced as a
  one-line status-bar note by `_orphan_raw_note` in `main.py`), never deleted, since it's the
  only truly unrecoverable data in the project. **Garbage-collection failures are silently
  ignored** — anything left behind is just an unreferenced file, harmless to correctness, and
  gets picked up on the next pass.

### Validation (v3 §6.2, §6.3)

There is no repair, no invariant-cross-checking command, and no "which side is truth" question
in v3 — since a commit can never leave a half-written file behind, the only failure mode worth
checking for at open time is a catalog pointing at a version file that was never written (an
implementation bug, not a torn write).

- **`project_store.check_refs(folder, cat)`** is the entire validation: for every source and
  individual the catalog lists, confirm `raw_xyz_path`/`assignment_path`/`tree_dir`'s files
  `exists()` — no array contents are read, so it costs a few dozen `exists()` calls regardless
  of project size. Returns the list of missing paths (empty = fine).
- If `check_refs` finds anything missing, `TreeStore.open` raises `ProjectRefsMissingError`
  (carrying `rev`, `missing`, and `prev_rev`) instead of returning a store. `MistApp.
  _open_with_prev_generation` catches it and asks the user "open the previous generation
  instead? / cancel" — choosing to proceed re-points `project.json` at `prev_rev` (verified
  first via a fresh `check_refs`) and reopens. There is no automatic repair of either
  generation's data.
- If `project.json` itself is missing (but `revs/` still has catalogs), `TreeStore.open` raises
  `ProjectPointerMissingError(latest_rev)` (`latest_rev` from `project_store.find_latest_rev`,
  the highest-sequence catalog present). `MistApp._regenerate_pointer` asks the user to confirm
  before writing a fresh `project.json` pointing at that catalog (with its `parent` as
  `prev_rev`) — never done silently.
- Checking invariants 1–11 (array-length/content cross-checks) and any repair/regeneration
  command are explicitly out of scope for this version (v3 §11) — if disk data is ever suspected
  to be internally inconsistent, the only recourse today is re-pointing at `prev_rev` by hand.

### Data model

`TreeStore` keeps two things: `meta` (the current generation's catalog, covering loaded *and*
unloaded items) and the loaded pools. All dicts are keyed by the integer `source_id` / `tree_id`
issued by `meta.next_source_id` / `next_tree_id` (monotonic, never reused); the string keys in
`revs/<rev>.json` are just JSON serialization.

- `TreeStore.meta: Catalog` (`core/project_store.py`) — `sources[sid] = SourceEntry(name, ref,
  n_points, n_assigned, bbox)` and `trees[tid] = TreeEntry(name, ref, n_points, sources{sid:
  count}, bbox)`. `source_names` / `tree_names` are read-only properties over it. The `ref` field
  is the rev id of the generation whose on-disk version of that object is current — most objects
  just carry the same `ref` forward generation after generation until they're actually edited
  (v3 §4.2/§4.4). The summaries are updated in memory as soon as an edit happens, so the panel's
  unclassified-% follows along before a save.
- `TreeStore.loaded_sources: dict[int, SourcePool]` — `xyz (M,3) float64` + `local_id (M,) int32`,
  only the points with `assignment == 0`.
- `TreeStore.loaded_trees: dict[int, TreePool]` — `xyz (K,3) float64` + `source_id (K,) uint16` +
  `local_id (K,) int32`.
- `TreeStore.pending: dict[int, list[tuple[np.ndarray, int]]]` — `source_id -> [(local_id array,
  new tree_id), ...]`, the assignment write-backs owed to disk. Appended by `create_tree` for both
  kinds of source (points taken from the unclassified pool and points stolen from another
  individual produce the same record shape).
- `TreeStore.dirty_trees: set[int]` — individuals whose `data/trees/<tid>/` files must be written
  fresh under the next generation's rev id on save.
  A `create_tree` that steals points puts **both** the new and the robbed individual in here.
  `has_unsaved_changes()` is `bool(pending or dirty_trees)`.
- `TreeStore.source_colors` / `tree_colors: dict[int, list[float]]` — RGB (0–1) per source/
  individual, assigned from `PALETTE_COLORS` by id and overridable via `set_source_color` /
  `set_tree_color`. **Not persisted.**
- `TreeStore.view_state["visible_indices"]: dict[PoolKey, np.ndarray]` — **primary output** (what
  the view reads). Row numbers *within that pool*, i.e. `clip_mask` filtered by
  `source_visible`/`tree_visible` and AND-ed with `height_range`. Because the pools are already
  the buckets, `_update_visible_indices()` is a plain loop over the two pool dicts — the old
  lookup-table over `assignment` values is gone (docs §6.3). It re-runs at the end of every
  mutator (`load_*`, `unload_*`, `set_source_visible`, `set_tree_visible`, `set_source_locked`,
  `set_tree_locked`, `set_height_range`, `clip_by_indices_exclude`, `undo_clip`, `reset_clip`,
  `create_tree`).
- `TreeStore.view_state["clip_mask"]: dict[PoolKey, np.ndarray[bool]]` — feeds `visible_indices`.
  A **bool mask** the length of that pool (`True` = not manually hidden, 1 byte/point instead of
  the old int32 index array, docs §12.2). `clip_by_indices_exclude` ("Hide") just writes `False`
  at the selected rows (`mask[removed] = False`); `flatnonzero` only happens once, in
  `_update_visible_indices()`, to build `visible_indices`. Hiding never changes which pool a point
  is in. (There is no keep-outside primitive — "keep only the selection" is Invert→Hide.)
- `TreeStore.view_state["clip_history"]: deque(maxlen=20)` — feeds `visible_indices` (Undo).
  **Deltas, not snapshots**: `{PoolKey: removed_rows}`. Cleared by `create_tree` and by every
  load/unload, because those change pool row numbering.
- `TreeStore.view_state["source_visible"] / ["tree_visible"]: dict[int, bool]` — feed
  `visible_indices`, per pool. A source's flag only affects its unclassified pool; individuals
  from that source are separate pools with their own flags. Their keys live exactly as long as
  the pool does: `load_*` **assigns** the defaults (`True` / `False`, not `setdefault`) and
  `unload_*` pops them, so a pool that is unloaded and loaded again always comes back visible
  and unlocked (docs/unload_visibility_reset_plan.md). Colors do **not** follow this rule — they
  are keyed by catalog entry and survive an unload.
- `TreeStore.view_state["height_range"]: tuple[float, float] | None` — feeds `visible_indices`,
  applied to both pools as an extra AND on Z. Not undoable.
- `TreeStore.view_state["selectable_indices"]: dict[PoolKey, np.ndarray]` — **secondary output**
  (what polygon selection reads): `visible_indices` minus locked pools. Recomputed in the same
  pass.
- `TreeStore.view_state["source_locked"] / ["tree_locked"]: dict[int, bool]` — feed
  `selectable_indices`. Locking leaves the points rendered but unselectable, and since "Hide" only
  ever subtracts selected rows, locking protects them from being hidden with no special-case code.
  Same pool-length lifetime as `source_visible`/`tree_visible` above — an unload pops it, a reload
  always comes back unlocked.
- `TreeStore.unclassified_percent() -> dict[int, float]` — computed from
  `meta.sources[sid].n_points/n_assigned`, so it answers for **unloaded** sources too.
- `TreeStore.project_bbox()` / `loaded_bbox()` — unions of the json-cached bboxes (no npy reads),
  used for the camera reset and the height-slider range.
- `TreeStore.visible_xyz_bounds()` — the point-measured sibling of `visible_bbox()`, used by
  Height Clip's preview planes (XY) and Z slider range (Z) (see "Height clip" above); unlike
  `visible_bbox()` it reads the loaded pools' actual `xyz`/`clip_mask` rather than the catalog's
  cached bbox, excludes `height_range` from the measurement, and returns `None` with no fallback
  when nothing is visible. `visible_xy_bounds()` is a thin wrapper returning just its first four
  elements. `_visible_masks()`'s eye+clip_mask (no `height_range`) filter now has **four**
  readers, not three: `visible_xyz_bounds()` here, `_update_visible_indices()` (which additionally
  applies `height_range`), `visible_indices_ignoring_height()` (below), and
  `visible_pool_z_bounds()` (below) — all four must be kept in sync if that filter ever changes
  (docs/height_clip_edit_polish_plan.md §4.4.1).
- `TreeStore.visible_indices_ignoring_height()` — `visible_indices` with the `height_range` step
  skipped (eye + `clip_mask` only), a read-only API with no `view_state` side effects. Feeds
  Height Clip's Edit-mode redraw (`MistApp._redraw_height_edit`, see "Height clip" below), which
  needs the out-of-band points too so it can paint them dimmed rather than dropping them.
  `_novh_cache` caches the per-pool `np.flatnonzero(mask)` result the same `is`-identity way
  `_vis_cache` does; it must be popped on `unload_source`/`unload_tree`/`unassign_tree` and
  cleared on `reset_clip()` alongside `_vis_cache`/`_xyz_cache`, or Edit mode would draw stale row
  numbers into a pool that has since shrunk or been unloaded (docs/height_clip_bottom_bar_plan.md
  §4.3).
- `TreeStore.visible_pool_z_bounds()` — same pools as `visible_indices_ignoring_height()`, but
  returns each pool's measured `(z_min, z_max)` instead of row indices — a read-only API with no
  `view_state` side effects. Feeds `_redraw_height_edit`'s all-in/all-out short-circuit (see
  "Edit-mode dark-out rendering" below): it reuses `_pool_xyz_bounds`'s `_xyz_cache` (`is`-keyed,
  same cache `visible_xyz_bounds()` warms on Edit entry) rather than adding a new one, so calling
  it right after `visible_xyz_bounds()` costs no extra scan (docs/height_clip_edit_polish_plan.md
  §4.4.1).
- `TreeStore.open(folder, rev=None) -> TreeStore` — `rev=None` follows `project.json` as usual;
  passing an explicit rev id opens that generation directly without consulting the pointer, which
  is how `MistApp._open_with_prev_generation` and `_regenerate_pointer` re-open after recovery
  (see "Validation") without a second round-trip through the pointer file.
- `TreeStore.save() -> bool` — `False` and no disk writes at all when there is nothing to save
  (see "Project persistence"); `True` once a new generation has been committed.
- `TreeStore.rename_tree(tree_id, new_name) -> bool` — `True` if it committed a new generation on
  the spot (no unsaved changes were pending), `False` if the rename was folded into `meta` only
  and will ride along with the next `save()`.
- `TreeStore.orphan_raw_source_ids: list[int]` — `raw/sources/<sid>/` directories the last garbage
  collection found unreferenced by either kept catalog; never auto-deleted, surfaced as a status
  note only (see "Generational commit").

### Selection flow (polygon clip)

This is the core interaction and spans all three layers — read all of them together when
touching selection logic:

1. `LeftPanel` emits `sig_polygon_select` → `MistApp._on_start_polygon` →
   `PointCloudScene.start_polygon_selection()` (disables camera interaction, enters polygon mode).
   The guard is "at least one pool is loaded" (`TreeStore.has_loaded_pools()`).
2. `PointCloudScene` collects screen-space vertices on left-click, draws a yellow guide line,
   and on right-click (≥3 points) calls `on_polygon_selected(screen_pts)`.
3. `MistApp._on_polygon_selected`:
   - Reads `TreeStore.view_state["selectable_indices"]` to get the current candidate rows, keyed
     by PoolKey (visible+unlocked unclassified pools and individual pools alike — both are
     selectable, and the code treats them identically).
   - Fetches the composed scene→canvas homogeneous matrix once via
     `PointCloudScene.screen_projection_matrix()` and validates it against Vispy's actual chain
     transform on a ≤1024-point sample (`verify_projection_matrix`). This is the **only** projection
     path — the old per-pool `world_to_screen` chain-transform fallback was removed in phase 4
     (docs §12.3): on mismatch `_on_polygon_selected` shows an error dialog and aborts the
     selection instead of silently switching implementations (an untested fallback path is a
     liability, not a safety net). (Never hand-roll MVP math here — a hand-rolled matrix once
     caused selection drift; the sample check exists to keep the single-matmul fast path honest
     against Vispy.)
   - Runs `_select_in_polygon` (module-level helper in `main.py`): chunked (2M-point) gather +
     single matmul projection, drops behind-camera points (`w <= 0`), prefilters by the polygon's
     screen bbox, then ray-casts (`_points_in_polygon`) only the bbox survivors.
   - Accumulates hits into `self._selected` — a **per-pool bool mask** of full pool length
     (`mask[indices[inside]] = True`), so multiple polygons add to the selection with no sorting.
     Invariant: only masks with ≥1 True are stored, so `if not self._selected:` means "no
     selection". `_selected_as_indices()` converts masks to row-index arrays at the TreeStore API
     boundary (Hide, Create Tree); `_selection_count()` sums mask bits for status text.
   - Calls `MistApp._redraw()` to re-render.
4. "Hide" → `MistApp._on_hide_selected` → `TreeStore.clip_by_indices_exclude`
   clears the selected rows in `clip_mask` (`mask[removed] = False`; pushes only
   the **removed-row delta** onto `clip_history` for Undo, then recomputes `visible_indices`)
   → `_redraw()`.
   Hiding never moves points between pools, so hiding part of an individual just hides those
   points without touching its membership. Because locked sources/individuals are excluded from
   `selectable_indices`, their points can never be in the selection and so are never subtracted
   here — locking protects them from Hide automatically, with no special-case code. This is the
   **only** clip primitive (there is no keep-outside operation).
5. "Invert" → `MistApp._on_invert_selection` rebuilds `self._selected` as
   `selectable_indices` minus the current selection (per pool, as mask ops:
   scatter `selectable` into a fresh mask then `&= ~old`), so locked/hidden/
   already-selected points are excluded from the result. It does not touch `clip_mask` (it
   only changes which points are selected) → `_redraw()`. "Keep only the selection" (the old
   "Keep In") is therefore done as **Invert then Hide**.
6. Undo/Reset map to `TreeStore.undo_clip()` / `TreeStore.reset_clip()` — `clip_by_indices_exclude`
   pushes the removed-row delta onto the `clip_history` deque; `undo_clip` re-adds that delta
   to `clip_mask` (`mask[removed] = True`), so Undo unwinds the last Hide.

### Individual (tree) creation flow

- "Create Tree" button → `MistApp._on_create_tree`: prompts for a name via `QInputDialog`
  (defaulting to `tree_{meta.next_tree_id:03d}`), then calls
  `TreeStore.create_tree(name, self._selected_as_indices()) -> tree_id`.
- `TreeStore.create_tree` issues `tree_id` from `meta.next_tree_id` and **moves the selected rows
  between pools** (docs §6.4):
  - rows taken from an unclassified pool contribute `source_id = that source` and the pool's
    `local_id`; the source pool shrinks and `meta.sources[sid].n_assigned` grows
  - rows taken from another individual's pool carry their `source_id`/`local_id` over unchanged;
    that individual shrinks and lands in `dirty_trees` too
  - either way a `pending` record `(local_id array, new tree_id)` is appended per originating
    source, which is what lets an individual be re-segmented **while its source is unloaded**
- Shrinking a pool renumbers its rows, so `clip_mask` is shrunk to match (`mask = mask[keep]` —
  simple boolean indexing now that it's a bool mask rather than an index array, docs §12.2;
  manual Hides survive a Create Tree) and `clip_history` is cleared (you cannot Undo past an
  individual-creation point — kept simple deliberately).
- The new individual is registered in `meta.trees` (name, n_points, per-source counts, bbox), gets
  a `PALETTE_COLORS` color and `tree_visible`/`tree_locked` defaults, and is **loaded** — it
  appears immediately as the `tree:<tid>` layer. `_on_create_tree` then calls `TreeStore.save()`
  itself (see "Project persistence") — nothing is written to disk until that call, but that
  happens automatically right after `create_tree`, not on a separate user action.
- Creating an individual from an empty selection is allowed and leaves a 0-point entry; empty
  individuals are never auto-deleted (docs §13).
- `MistApp._refresh_tree_panel` is the single caller that rebuilds both Tree sections:
  `RightPanel.update_project_trees(tree_names, tree_loaded)` (all individuals, from the
  `project.json` cache — no `n_points` argument; point counts live only in the Advance table,
  docs/project_panel_folder_plan.md §4.6) and `RightPanel.update_loaded_trees(tree_names, tree_colors, tree_locked,
  tree_visible)` (loaded individuals only — `main.py` pre-filters the dict to `loaded_trees`
  before calling). `sig_tree_visibility(tree_id, visible)` → `MistApp._on_tree_visibility` →
  `TreeStore.set_tree_visible`, resets `self._selected`, and refreshes the scene.
- Double-clicking a name in **either** Tree list starts inline editing (`ProjectTreeView`/
  `LoadedTreeView`'s own standard `QTreeView` cell editor — the Name column is the only
  `ItemIsEditable` cell on a Tree row, `edit_tree_name(tree_id)` starts the same edit
  programmatically for the context-menu path below). Enter or focus-out confirms the new name
  (`model.itemChanged`, gated by a `_building` flag so a model rebuild is never misread as a
  rename, emits `RightPanel.sig_tree_renamed(tree_id, new_name)` via `QTimer.singleShot(0, ...)`
  → `MistApp._on_tree_renamed` → `TreeStore.rename_tree`, which commits a new generation on the
  spot **only if there are no unsaved changes** — otherwise the new name just sits in `meta` and
  rides along with the next `save()`, v3 §5.6); ESC cancels with no change (the tree view's own
  editor behavior). Empty or whitespace-only input is ignored. Rename only touches the catalog,
  never the npy files, so it works whether or not the individual is loaded — this is why both the
  Project and Loaded Tree sections offer it (the design doc's §11.2 wording lists rename
  under both panels; rather than pick one, both stay wired to the same `sig_tree_renamed` →
  `TreeStore.rename_tree` path, so there is only one place the actual rename logic lives). The same
  row's right-click context menu offers **"Rename"** (individual rows only), which calls
  `edit_tree_name(tree_id)` to start the identical inline edit — a second entry point onto the same
  one rename path, no new signal (docs/rename_tree_plan.md §3.1). A duplicate name is rejected:
  `MistApp._tree_name_taken` (case-sensitive, excluding the individual being renamed) checks
  before calling `TreeStore.rename_tree`; on a collision `_on_tree_renamed` shows a
  `QMessageBox.warning` and calls `_refresh_tree_panel()` to restore the original name in place of
  the rename, with `core/` left untouched (docs/rename_tree_plan.md §3.2).
- An individual row's context menu also offers **"Return to Unassigned"** (un-assign, individual rows
  only, appended after a separator at the end of the menu) → `RightPanel.sig_tree_unassign_requested
  (tree_id)` → `MistApp._on_tree_unassign_requested` → `TreeStore.unassign_tree` (v3 §5.7,
  docs/unassign_tree_plan.md). This deletes the individual and returns all of its points to their
  originating sources' unclassified points (not to whichever individual they may have been stolen
  from — un-assign means unclassified, not undo). The confirmation dialog can be shown for an
  **unloaded** individual too, since name/point-count come from `meta` before the call;
  `unassign_tree` loads the individual itself if needed (`load_tree` is idempotent). A source that
  is loaded gets the returned points appended to its unclassified pool immediately (required to
  keep invariant 11 — the two pools must stay disjoint); an unloaded source gets nothing done in
  memory, just a `pending` record, and the points reappear naturally next time that source is
  loaded. `unassign_tree` must remove the individual from `dirty_trees` — otherwise the next
  `save()` raises `RuntimeError` (§5.2 step 2 expects every dirty tree to still be loaded).
  `next_tree_id` is never rolled back, so the deleted id is never reused. Deleting the catalog
  entry needs a new generation exactly like a rename (§5.6): a 0-point individual (no `pending`
  recorded) commits one on the spot, otherwise the deletion rides along with the next `save()`.
  Because the deletion mutates `TreeStore.meta.trees` directly (so the removal is visible
  immediately, before any save), `TreeStore._commit_generation`'s `prev_cat` return value would
  otherwise also already be missing the entry — corrupting `_collect_garbage`'s reference set and
  deleting the individual's on-disk data a generation too early. `TreeStore` stashes the removed
  `TreeEntry` in `_unassigned_tree_snapshot` and `_commit_generation` restores it into `prev_cat`
  only (never into the new catalog) right before returning, so the data survives for exactly one
  more generation as documented (v3 §5.7) before the next save's garbage collection reclaims it.

### 所属確認 (Identify)

A click-to-inspect pick mode that reports which source/individual a point belongs to, separate
from polygon selection:

- "Identify Point" button (`LeftPanel._btn_identify`) → `sig_identify_pick` →
  `MistApp._on_start_identify`: warns if nothing is loaded yet, otherwise calls
  `PointCloudScene.start_identify_mode()` and the button relabels to "Pick point... (Esc to
  cancel)" until a pick completes or is cancelled (`LeftPanel.reset_identify_button()`).
- The next left-click in the scene calls back `MistApp._on_identify_pick(screen_pt)`, which shows
  `_show_busy("Searching...")` and delegates the search to `MistApp._pick_nearest_visible(screen_pt)`
  (shared with the camera-pivot pick below, docs/identify_speed_plan.md §4) before closing the
  dialog. `_pick_nearest_visible` scans `TreeStore.view_state["visible_indices"]` (same candidate
  set the camera-pivot pick and polygon selection use) but never projects every candidate point to
  screen space the way `PointCloudScene.world_to_screen` does: it turns the click's
  `±CENTER_PICK_RADIUS_PX` square into 4 linear inequalities on world coordinates
  (`core.picking.pick_planes`), evaluates those in `PICK_CHUNK`-sized chunks
  (`core.picking.nearest_on_screen`) so only the handful of points that actually land inside the
  square ever get a real (divide-by-w) distance computed, and skips whole pools outright via their
  catalog bbox when that bbox can't reach the square at all (`TreeStore.pool_bbox`,
  `core.picking.box_rejects` — an O(1) check that reads no `.npy`). The projection matrix itself
  (`PointCloudScene.screen_projection_matrix()`) is still fetched and verified
  (`verify_projection_matrix`) exactly once per click, not once per pool. Answers are identical to
  the old exhaustive scan (see the plan's §4.2 proof and its 2,200-trial cross-check, §4.5) —
  this only changes how fast the search finds the same nearest point. `PointCloudScene.
  world_to_screen` itself is unchanged and still used elsewhere (see below).
  - **The winning PoolKey is the answer** — `("src", sid)` highlights the owning source,
    `("tree", tid)` the owning individual. There is no assignment array to consult (docs §6.1),
    which is the same highlight state the right-panel row-selection highlighting uses
    (`RightPanel.set_highlight` → `LoadedTreeView.set_highlight`, which selects the row and calls
    `scrollTo(index, QTreeView.PositionAtTop)` — a collapsed folder is auto-expanded first,
    docs/identify_scroll_plan.md, docs/loaded_panel_treeview_plan.md §4.3). The selection is set
    without emitting `sig_source_highlighted`/`sig_tree_highlighted` (a `_syncing` flag on the
    view suppresses it), since re-emitting would immediately clear `_identify_active` below.
  - `PointCloudScene.show_pick_label(text)` draws a small Qt overlay label ("source / <name>" or
    "tree / <name>") near the cursor; `hide_pick_label()` removes it.
  - Sets `self._identify_active = True` and calls `_redraw()` to apply the highlight color —
    `dlg.close()` for the busy dialog above happens right after `_redraw()`, not before, since
    recoloring the hit pool's layer (a GPU re-upload for a large source) is itself part of the
    wait (docs/identify_speed_plan.md §5.4); `show_pick_label`/`set_status` are called only once
    the dialog is gone. On a miss the dialog is closed immediately and `hide_pick_label()` runs
    with no highlight change.
- Escape (see "Keyboard" below) cancels an in-progress pick via
  `PointCloudScene.cancel_identify_mode()` + `hide_pick_label()` +
  `LeftPanel.reset_identify_button()`, and additionally — if a pick result is currently shown
  (`self._identify_active`) — clears the highlight (`_highlighted_source_id`/`_tree_id` reset,
  `RightPanel.set_highlight(None, None)`) and redraws, so Escape both cancels pending picks and
  dismisses the last identify result.

### Color customization

- Each row in `LoadedTreeView`'s Source/Tree folders (populated via `RightPanel.
  update_loaded_sources`/`update_loaded_trees`, loaded pools only — see "right_panel.py" above)
  shows a lock icon, an eye icon, and a color-swatch icon in three fixed-width columns
  (`DecorationRole` `QIcon`s, not buttons — clicking the cell toggles the icon in place and emits
  the corresponding signal, docs/loaded_panel_treeview_plan.md §1.1). Individual rows' Name cell is
  editable (double-click to rename — see "Individual (tree) creation flow" above); source rows'
  is not. Neither folder has a load/unload context menu — that lives on the **Project**
  group's rows instead (see "Lazy loading").
- Selecting a source or individual row in the Loaded lists **highlights** it: the row is the
  `QTreeView`'s own selected row (`SingleSelection`, so Source/Tree exclusivity is automatic — no
  two ids to keep in sync by hand) and that source's/individual's points are recolored white
  (`HIGHLIGHT_COLOR`) in the 3D view. Selecting a row emits `sig_source_highlighted(source_id |
  None)` / `sig_tree_highlighted(tree_id | None)` — these signals are declared `pyqtSignal(object)`
  and carry the value directly (`None` = clear) rather than the old `id ≥ 1 / -1` sentinel, so
  there is no decode step duplicated between `LoadedTreeView` and `MistApp` (docs
  implementation_plan.md carryover note) — `MistApp._on_source_highlighted` / `_on_tree_highlighted`
  just assign the incoming value to `self._highlighted_source_id`/`_tree_id` and `_redraw()`.
  Clicking the already-selected row again clears the selection and emits `None`
  (`LoadedTreeView.mousePressEvent` handles this directly, since Qt doesn't toggle-deselect a
  `SingleSelection` view on its own). Highlight is view-only — never persisted, and the Project
  panel's rows don't support it (nothing to recolor for an unloaded pool; その選択は見た目だけ,
  docs/project_panel_treeview_plan.md §1.3). The row is drawn with Qt (Fusion)'s default selection
  color (`#308cc6`, same for `Active`/`Inactive`) — `LoadedTreeView` writes no
  `QTreeView::item:selected` QSS of its own (docs/loaded_panel_treeview_plan.md §1.4).
- Clicking a swatch cell opens `_show_palette_popup` (a popup grid of the `PALETTE_COLORS`),
  anchored to that cell's `visualRect(index)` (the `anchor_rect` parameter,
  docs/loaded_panel_treeview_plan.md §4.5). The cell matching the row's current color (passed as
  `current=`) is marked with an × overlay (`_cross_icon`, drawn black or white depending on that
  cell's luminance) so the active color is identifiable. Picking a color emits
  `sig_source_color_changed(source_id, color)` / `sig_tree_color_changed(tree_id, color)` →
  `MistApp._on_source_color_changed` / `_on_tree_color_changed` → `TreeStore.set_source_color` /
  `set_tree_color`, then `RightPanel.update_loaded_sources` / `update_loaded_trees` (to refresh the
  swatch icon) and `_redraw()` (to recolor the points in the scene).
- Clicking the lock icon toggles it immediately (icon swapped in place, no rebuild) and emits
  `sig_source_lock_changed(source_id, locked)` / `sig_tree_lock_changed(tree_id, locked)` →
  `MistApp._on_source_lock_changed` / `_on_tree_lock_changed` → `TreeStore.set_source_locked` /
  `set_tree_locked` (updates `view_state["source_locked"]`/`view_state["tree_locked"]` and
  recomputes `selectable_indices`). No redraw is needed since `visible_indices` is unchanged, and
  `main.py` doesn't rebuild the panel either — the toggled icon is the only visible feedback until
  some other change triggers a real `refresh()` (deliberate, docs/loaded_panel_folder_plan.md §4.3).
  Both eye and lock are reset by an unload, same as `view_state["source_visible"]` above
  (docs/unload_visibility_reset_plan.md).
- Color changes are **runtime-only and never persisted** — `project.json` does not store colors,
  so reopening the project reassigns every source/individual its `PALETTE_COLORS`-by-id default
  (any manual swatch picks are lost). See "Project persistence" above.
- The Loaded group's shared column header has a single eye icon (column 1) that shows/hides
  every Source **and** Tree row at once, independent of each row's own eye icon
  (docs/loaded_panel_folder_plan.md §4.7 — this replaced two separate per-section eyes so a click
  can't trigger two redraws). Clicking that header section emits `sig_all_visible(visible)` →
  `MistApp._on_all_visible`, which calls `TreeStore.set_source_visible`/`set_tree_visible` for
  every **loaded** source/individual — `meta.sources`/`meta.trees` would also write unloaded ids,
  and since `unload_*` pops those flags on unload, writing them there would make a popped key
  reappear while still unloaded (docs/unload_visibility_reset_plan.md §2.3) — and then redraws
  exactly once — it does **not** rebuild either panel. The row eye icons are updated in place by
  `LoadedTreeView.set_all_visible()` before the signal is emitted, exactly like a single row's own
  eye toggle — going through `refresh()` would tear the model down (`model.clear()` drops the
  columns *and* the vertical scrollbar, so the `Stretch` Name column is briefly recomputed against
  a ~14px wider viewport) and the column widths visibly jump for a frame
  (docs/loaded_all_eye_refresh_plan.md §2.2). It does not call `_refresh_view_bounds` — the
  height-clip Z range is deliberately **not** recomputed on an eye toggle (docs §11.4). It does
  get re-measured the next time Edit is entered, though — `_on_height_edit_toggled(True)` always
  re-runs `visible_xyz_bounds()` from scratch (see "Height clip" below). `LoadedTreeView`'s header
  eye icon carries no memory of its own — `_all_rows_visible()` derives the on/off state from the
  currently listed rows' own eye flags on every redraw, so it can never drift from what the rows
  actually show; clicking a header showing "off" while rows are in a mixed state always turns
  everything **on** (docs/unload_visibility_reset_plan.md §4).

### Height clip

The "Height Clip" group in the side panel is now just 4 widgets, stacked vertically — a heading, a
`Range: 12.30 – 18.40` / `Range: off` label, then `Edit` and `Reset` side by side in an
equal-width row below it (docs/height_clip_bottom_bar_plan.md §3.1). There are no sliders and no
Apply button in the side
panel anymore: entering Edit floats `ui/height_clip_bar.py: HeightClipBar` — a single hand-built
dual-handle `RangeSlider` (values are plain floats; `HEIGHT_SLIDER_SCALE` is gone along with the
old `QSlider`s that needed it) plus Apply/Cancel — at the bottom-center of the 3D view as a Qt
child widget of `canvas.native` (`PointCloudScene.attach_bottom_overlay`, see "scene.py" above),
not stacked under the 3D view in a layout. This was a deliberate choice over a layout-based bar:
parenting it onto the 3D view means entering/leaving Edit never resizes the viewport, whereas
adding/removing a row below it would (§8 of the plan). **Edit mode also changes what's drawn**:
while it's open, points outside the current band are shown too, in a darkened color, instead of
disappearing the way an applied `height_range` normally makes them — see "Edit-mode dark-out
rendering" below. **Dragging the bar's `RangeSlider` also drops the whole 3D view into the same
operation-in-progress LOD used during camera drag/wheel/pivot animation** (`MistApp.
_on_height_interaction_toggled` → `scene.begin_overlay_interaction()`/`end_overlay_interaction()`,
docs/height_clip_slider_perf_plan.md §4.1) — points read temporarily coarser while the handle is
held, exactly like rotating the camera, and snap back to full resolution on release; this is
what keeps the slider itself responsive on a multi-million-point load (see "Interaction LOD"
below, under "Scene layer convention").

**Edit mode** exists because the old design had no reliable exit for the preview planes: moving a
slider fired `sig_height_range_preview` regardless of whether Apply/Reset/Close Project ever ran
afterward, so the planes could be left floating in the scene indefinitely. The fix bundles "planes
are visible", "the bar is visible", "out-of-range points are drawn", and "editing" into one state:

- **Invariant:** the preview planes are visible **iff** the bottom bar is visible **iff**
  out-of-range points are being drawn **iff** `LeftPanel._height_edit is True`. There is exactly
  one exit path, `LeftPanel._end_height_edit()`, and it always emits `sig_height_edit_toggled(False)`
  (docs/height_clip_bottom_bar_plan.md §3.3, extending the original 2-way invariant of
  docs/height_clip_edit_plan.md).
- **Non-Edit (default):** the bottom bar is hidden, `Reset` is enabled only when a `height_range`
  is currently applied, and the preview planes are hidden. This is also the state at startup,
  before any project is open. Unlike Edit itself, `Reset` works from outside Edit too — it doesn't
  require entering Edit first.
- **Edit:** the side panel's `Edit` button stays enabled and relabels to `Cancel` (its tooltip
  says it cancels, same as the bar's `Cancel` / `Esc`); the bottom bar appears with Apply/Cancel;
  the preview planes appear; points outside the current band are drawn dimmed.
  - `LeftPanel._begin_height_edit()` sets `_height_edit = True`, emits
    `sig_height_edit_toggled(True)` **before** the first preview so `MistApp` can establish the XY
    extent first, then emits an initial `sig_height_range_preview` so the planes appear
    immediately even before the user touches the bar.
  - `MistApp._on_height_edit_toggled(True)` calls `self.store.visible_xyz_bounds()` (an
    **actual-point measurement** over eye + `clip_mask`, deliberately excluding `height_range` —
    see below, docs/height_clip_z_bounds_plan.md, extending docs/height_clip_visible_extent_plan.md)
    **once** and uses the result for both halves of Edit setup: the first four elements
    (`b[:4]`, XY) become `self._clip_xy_bounds` (the preview planes' extent), and the last two
    (`b[4:]`, Z) — combined with whatever `height_range` is currently applied, via
    `core.format_utils.height_slider_bounds(measured_z, applied)` — become the bar's `RangeSlider`
    **bounds** via `panel.set_height_bounds(z_lo, z_hi, applied)`. Both halves come from the same
    single call, so the plane and the bar always reflect the same instant. This is distinct
    from `_fit_bbox()`/`TreeStore.visible_bbox()`/`loaded_bbox()`, which stay catalog-bbox-based
    and are used only by Zoom to Fit / view presets / the clamp baseline — using those here would
    balloon the plane (and the bar's travel) to a whole source's extent whenever that source
    is still loaded, even if the user is only working on one small individual carved out of it
    (the catalog bbox for a loaded source is always the *whole* source, never what's actually
    left visible after Hide/polygon-clip, and it doesn't look at eye state at all). `height_range`
    is excluded from the measurement because including it would make Apply-then-reedit shrink the
    result every cycle — a self-referential shrink, since applying a height band drops the
    out-of-band points from `visible_indices`, so re-measuring after Apply would measure only the
    already-narrowed remainder. For the plane this just looks worse each cycle; for the bar
    it is worse than cosmetic — once the travel has shrunk to the applied band, the user can never
    drag back out of it, so the filter becomes permanent. `height_slider_bounds` avoids this by
    taking the **union** of the measured Z and the currently-applied `height_range`, so the
    applied band is always representable on the bar even right after a Hide has shrunk the
    measured extent below it (docs/height_clip_z_bounds_plan.md §1.3) — when nothing is applied
    (`applied is None`) the union has nothing to add, so the bar's range is just the measured Z.
    `visible_xyz_bounds()` has exactly this one call site, so `TreeStore._xyz_cache` is always
    **cold** the first time Edit is pressed after any edit (Hide/polygon-clip/Create Tree all
    swap in a new `xyz`/`clip_mask` object, dropping the cache per invariant V) — this is why the
    column-wise `_xyz_minmax` (§3.2/§4.3 of docs/height_clip_edit_polish_plan.md), not the cache,
    is what actually keeps Edit's startup fast; `axis=0` reductions were 5–7× slower on the same
    cold-cache path.
    Right after `set_height_bounds`, `_on_height_edit_toggled` also sets
    `self._height_edit_range = applied or (z_lo, z_hi)`, clears `_draw_cache`, calls `_redraw()`
    (which now takes the Edit-mode dark-out path, see below), and calls
    `scene.place_bottom_overlay()` to dock the bar immediately rather than waiting for the next
    resize event. It still never calls `store.set_height_range()` — pressing Edit only changes
    what's drawn and what the bar can reach, never `view_state["height_range"]` itself, so
    `visible_indices` (the set that Hide/polygon-selection/Create Tree/Export all read) never
    changes just from entering Edit mode. The XY/Z measurement itself is deliberately **not**
    recomputed while dragging or on an eye toggle — refitting mid-drag would make the plane/bar
    visibly resize under the user's cursor, and eye toggles must stay off `_redraw()`'s fast path
    (see "Interaction LOD" below). If `visible_xyz_bounds()` returns `None` (nothing visible —
    there is no fallback chain here, unlike `_fit_bbox()`), it calls `panel.cancel_height_edit()`
    and reports a status message instead of entering Edit with a stale/empty extent. **There are
    now three separate range-lookup systems, and they must not be conflated**:
    - `TreeStore.loaded_bbox()` → `MistApp._refresh_view_bounds` — the **clamp baseline** and
      group enable/disable, on load/unload/import/project open-close only. Catalog bbox, does not
      look at eye at all.
    - `TreeStore.visible_bbox()`/`_fit_bbox()` — **Zoom to Fit and view presets**. Catalog bbox
      (loaded + eye-on pools), with an unloaded-pool fallback chain.
    - `TreeStore.visible_xyz_bounds()` — **the Height Clip plane's XY extent and the bar's Z
      travel**. Actual-point measurement, eye + `clip_mask` only, `height_range` ignored, no
      fallback (see the `None` case above).
  - While dragging, `RangeSlider.sig_moved` → `HeightClipBar.sig_preview` → (connected straight
    through in `LeftPanel._make_height_clip_group`) `sig_height_range_preview(z_min, z_max)` fires
    on every tick — `MistApp._on_height_range_preview` sets `self._height_edit_range = (z_min,
    z_max)` (so a later redraw always uses the latest band even if no commit fires yet) and, when
    `self._clip_xy_bounds` is set, forwards to `PointCloudScene.set_height_clip_preview(z_min,
    z_max, self._clip_xy_bounds)` — it never calls `_redraw()` itself (see "Edit-mode dark-out
    rendering" below for why splitting is debounced separately from the plane).
  - **Apply** (`LeftPanel._on_height_apply_clicked`) reads `self._bar.values()`, records
    `_applied_range`, calls `_end_height_edit(restore=False)` (Edit ends, values are kept as-is),
    then emits `sig_height_range_changed(z_min, z_max)` → `MistApp._on_height_range_changed` →
    `TreeStore.set_height_range(...)`, clears `self._selected` and `self._height_edit_range`
    (normally already cleared via the `toggled(False)` path triggered inside `_end_height_edit`,
    but set again here so the outcome doesn't depend on signal-emission order), and redraws.
  - **Reset** (`_on_height_reset_clicked`) clears `_applied_range` to `None`, ends Edit the same
    way, emits `sig_height_range_reset` → `TreeStore.set_height_range(None)`, and snaps the
    bar back to `_z_bounds` via `set_height_bounds(*self._z_bounds)` — while Edit is open
    this is the **measured** range from `_on_height_edit_toggled` (the union described above), so
    Reset opens the bar to its full measured travel, not to the pre-Edit catalog baseline.
  - **Cancel** (`LeftPanel.cancel_height_edit()`, the public API `main.py` calls, wired from both
    `HeightClipBar.sig_cancel` and `Esc`) rewinds the bar to `self._applied_range` (the
    height_range actually applied to `TreeStore` — kept in sync by `set_height_bounds`'s `current`
    argument every time `_refresh_view_bounds` runs) via `_end_height_edit(restore=True)`,
    discarding whatever the bar was showing. `None` means "no filter" → the bar reopens to the
    full `_z_bounds` range.
  - **Esc** and **Close Project** both call `panel.cancel_height_edit()` so Edit can never be left
    running behind a mode switch or a project close (`main.py`'s `keyPressEvent` and
    `_close_project`). `RangeSlider.keyPressEvent` deliberately ignores `Key_Escape` (rather than
    consuming it) so the event bubbles up to `MistApp.keyPressEvent` even while the bar has
    keyboard focus.
  - `LeftPanel.set_height_clip_enabled(False)` (nothing loaded — see below) also force-ends Edit
    via `_end_height_edit(restore=False)` before disabling the group, so unloading everything while
    mid-edit can't leave the planes floating with no group to re-enable them. `_refresh_view_bounds`
    itself now also unconditionally calls `panel.cancel_height_edit()` at its very top — the plane's
    XY and the bar's Z range are both frozen at whatever was visible when Edit started
    (`height_clip_edit_plan.md` §1.2), so any load/unload/import that reaches
    `_refresh_view_bounds` invalidates that snapshot and Edit is closed rather than left showing
    stale extents (docs/height_clip_bottom_bar_plan.md §1.1).
  - `LeftPanel._apply_height_edit_state()` is the **single** place that reflects `_height_edit`
    onto widget state (the bar's visibility, the `Edit`/`Reset` buttons' enabled-ness and label,
    the Range label text) — every transition above ends by calling it (directly or via
    `_end_height_edit`/`_begin_height_edit`).
- The bar's **range** (`_z_bounds`) has a baseline that still tracks `TreeStore.loaded_bbox()` —
  the Z extent of the currently loaded sources/individuals only, not the whole project (docs
  §11.4) — recomputed by `MistApp._refresh_view_bounds` after project open/import/load/unload
  (never on an eye toggle, see "Color customization" above; `loaded_bbox()` doesn't look at eye
  at all, so an eye toggle wouldn't change its answer anyway). `loaded_bbox()` merges the
  json-cached per-source/per-tree bboxes of just the loaded ids, so no npy is read. **This
  baseline is what `_refresh_view_bounds` sets, but it is not the final word** — the moment Edit
  is entered, `_on_height_edit_toggled` re-measures and replaces it with the actual-point
  `visible_xyz_bounds()` union (see above); the baseline only matters between Edit sessions and
  right after a load/unload/eye-toggle change while Edit is closed (the bar is hidden then, so
  it's not visibly wrong, just not yet re-measured).
  - If nothing is loaded (`loaded_bbox() is None`), `TreeStore.set_height_range(None)` is forced
    and `LeftPanel.set_height_clip_enabled(False)` disables the whole group. This is
    `_refresh_view_bounds`'s job specifically — **not** `visible_xyz_bounds()`'s, which has no
    unloaded-pool fallback and would need one to answer "is anything loaded at all" (§1.4 —
    deliberately not given one, so the clamp baseline and the measured range stay two different
    layers with two different jobs: physically-possible-to-load vs. actually-visible-right-now).
  - Otherwise `core.format_utils.clamp_height_range(current, (z_lo, z_hi))` decides the bar's
    **current value**: `None` (no filter applied) stays `None` — only the range end stops move;
    an applied range is clamped into the new bounds and collapses to `None` (filter lifted) if
    clamping would leave `z_min >= z_max`. `LeftPanel.set_height_bounds(z_min, z_max, current)`
    takes this clamped value as its optional third argument, which it also stores into
    `_applied_range` and, via `_apply_height_edit_state()` at the end of `set_height_bounds`,
    refreshes `Reset`'s enabled state and the Range label (so Cancel's rewind target and the
    label always match what's actually applied).
- The preview planes' **XY extent** is no longer the whole project's bbox — `MistApp._xy_bounds`
  is gone, replaced by `MistApp._clip_xy_bounds`, which is only ever set once per Edit session (see
  above) and cleared back to `None` when Edit ends. `PointCloudScene.set_height_clip_preview` turns
  that XY bbox into a **square** via `core.format_utils.square_xy_extent(xy_bounds,
  HEIGHT_PLANE_MARGIN)` (`HEIGHT_PLANE_MARGIN = 1.2`, i.e. the square's side is
  `max(dx, dy) * 1.2`, centered on the bbox center) — a square makes the plane's edge visibly
  overhang the point cloud from a Top view instead of nearly coinciding with it. The two planes
  are a **unit-size** (1×1) `Plane` created once and thereafter repositioned/resized purely via
  `STTransform(scale=(side, side, 1), translate=(cx, cy, z))`, so dragging the bar never
  regenerates the plane's vertex buffer (only every Edit-session entry/exit pays that cost, at
  human interaction speed). `hide_height_clip_preview()` still just detaches (`parent = None`) and
  clears both planes. Each plane is drawn with `HEIGHT_PLANE_ORDER = 10` (`ui/scene.py`), always
  set **before** `plane.parent = self.view.scene` — vispy sorts a scene's children by `Node.order`
  on every draw (`children.sort(key=lambda ch: ch.order)`), but the sorted-order cache is only
  invalidated by a `children_change` event, never by an `order` write alone, so setting `order`
  after the node already has a parent would silently not take effect until the scenegraph shape
  changes again. This matters because the point-cloud `Markers` layers are themselves lazily
  created inside `commit_layers()` — a `:dim` layer for a source/individual that had no
  out-of-band points yet (e.g. the first tick of an Edit session) doesn't exist until the band
  first excludes some of its points, so without a forced `order` the plane could end up earlier
  in the child list than a `:dim` layer created after it, and — since the plane also writes to
  the depth buffer — silently occlude the darkened points behind it from some camera angles
  (docs/height_clip_edit_polish_plan.md §2.1/§3.1/§4.1). The plane's `set_gl_state` also carries
  `depth_mask=False` so the **other** plane (`min`/`max`) drawn after it isn't depth-tested away
  when both are visible from the same side; every other visual parented onto `view.scene` —
  the point-layer `Markers` (`_get_or_create_marker`), the rotation-pivot gizmo
  (`_center_marker`/`_center_axes`/`_center_circles`), and the polygon-selection guide line
  (`_polygon_line`) — explicitly restores `update_gl_state(depth_mask=True)` right after creation,
  since gloo's GL state is global and an unset key simply keeps whatever the previous visual left
  behind (§2.2/§4.2). `depth_mask=False` and the five `depth_mask=True` restores are a matched
  set — shipping one without the other is worse than shipping neither (§4.2).
  `depth_mask=False` also leaks **across frames**, not just within one: the plane is drawn last
  (`order=HEIGHT_PLANE_ORDER`), so the GL state at frame end is `glDepthMask(GL_FALSE)`, and
  `glClear` is affected by the buffer writemasks, so a leftover `glDepthMask(GL_FALSE)` makes
  `SceneCanvas._draw_scene()`'s `clear(depth=True)` a no-op for depth and the previous frame's
  depth values survive, punching background-colored holes into the next frame.
  `PointCloudScene._restore_depth_mask`, connected to `canvas.events.draw` with
  `position='first'`, puts `glDepthMask(True)` into the GLIR queue **before** the clear. The five
  per-visual `depth_mask=True` restores run **after** the clear and cannot substitute for it
  (docs/height_clip_depth_mask_clear_plan.md §3.2).
- Since `_update_visible_indices` applies `height_range` to `visible_indices`, polygon
  selection, individual creation, and other `visible_indices`-driven features automatically
  respect the height clip with no extra wiring — this is true whether or not Edit is currently
  open, since Edit never touches `height_range` (see above).

**Edit-mode dark-out rendering** (docs/height_clip_bottom_bar_plan.md §4) — while Edit is open,
points outside the current band are drawn too, dimmed, instead of disappearing the way an applied
`height_range` normally makes them (`_update_visible_indices` drops them from `visible_indices`
entirely). This needed a second read path, since `height_range`-filtering happens once, inside
`TreeStore`, with no way to ask for "the excluded rows too":

- `TreeStore.visible_indices_ignoring_height()` (see "Data model" above) returns the eye+`clip_mask`
  candidates with `height_range` skipped — Hide and eye are still respected, only the height band
  itself is bypassed. `MistApp._redraw_height_edit()` uses this instead of
  `view_state["visible_indices"]`, splits each pool's rows into `z >= z_min & z <= z_max` (inside)
  and the complement (outside) with a plain boolean mask on `xyz[idx, 2]`, and draws two layers per
  pool: `<layer_id>` (e.g. `src:12`) at the pool's normal color for the inside rows, and
  `<layer_id>:dim` (e.g. `src:12:dim`) at `core.format_utils.dim_color(color)` for the outside
  rows. Selected rows get the same in/out split on the shared `sel`/`sel:dim` layers instead of
  their own suffix. `dim_color` mixes each channel **toward the background** (`c*factor +
  bg*(1-factor)`, not a flat `c*factor`) specifically so a source whose own color is already dark
  doesn't sink into the `#1a1a1a` background and become indistinguishable from empty space — see
  `core/format_utils.py`.
  - This is a genuinely separate rendering path from the normal one, not a parameterization of it:
    `_redraw()` branches to `_redraw_height_edit()` at its very top whenever
    `self._height_edit_range is not None` (a new `MistApp` field, `None` outside Edit) and returns,
    skipping the single-layer-per-pool code entirely.
    `MistApp._draw_cache` (the `is`-identity cache that skips re-gathering `xyz[indices]` when
    `indices`/`sel_mask` haven't changed, see "Invariant V" below) is **not used** by
    `_redraw_height_edit` — the band moving doesn't change `indices`/`sel_mask` at all, so the
    cache would wrongly hit and keep drawing the split from before the band moved. `_draw_cache` is
    instead `clear()`-ed once on Edit entry and once on Edit exit (`_on_height_edit_toggled`) so
    the first redraw after either transition is never served a stale gather from the other mode.
  - **Two `set_layer` calls per pool per redraw is the cost of this feature**, and it isn't paid
    on every frame: `_redraw_height_edit()` only runs when `MistApp._on_height_range_committed`
    fires, and that's throttled by `HeightClipBar`'s own debounce (below), *not* on every
    `sig_preview` tick. `_on_height_range_preview` only updates `self._height_edit_range` and the
    preview plane's Z, deliberately without calling `_redraw()`. **The plane being cheap on every
    tick is not (only) about skipping the split** — dragging the bar now also holds the scene in
    the operation-in-progress LOD (`MistApp._on_height_interaction_toggled` →
    `scene.begin_overlay_interaction()`, see "Height clip" above and "Interaction LOD" below,
    docs/height_clip_slider_perf_plan.md §3.2/§4.1): without that, every `set_height_clip_preview`
    call's implicit `canvas.update()` would repaint the **static** buffer (up to `STATIC_BUDGET` =
    8M points) on every tick, which is the actual cost the old comment here undersold. On top of
    that, `set_height_clip_preview` no longer replaces the `Plane`'s `STTransform` object each
    tick — it mutates the existing transform's `scale`/`translate` in place (`scale` only when
    `xy_bounds` actually changed, which it never does mid-Edit; `translate` is the one thing that
    moves every tick) — reassigning `Node.transform` costs a disconnect/reconnect/transform-system
    rebuild that a plain attribute write on the same object avoids
    (docs/height_clip_slider_perf_plan.md §2.9/§4.5). The dark/light split itself is still not
    cheap (see below) — that's still gated on `sig_committed`, not `sig_preview`.
  - **Why the split is debounced separately from the plane** — a plain boolean mask + two gather
    copies per visible pool, measured (in this sandbox, not on real hardware — treat only the
    order of magnitude as meaningful) at roughly 25ms/1M pts and 140ms/5M pts, before the GPU
    upload `commit_layers()` adds on top — **these numbers are for when the split actually runs**;
    when the band fully contains or fully excludes a pool's points, `_redraw_height_edit()` skips
    that pool's empty-side gather and `set_layer` call entirely rather than computing and
    uploading a 0-length array (docs/height_clip_slider_perf_plan.md §4.4.2 — this is exactly the
    case right after entering Edit with no `height_range` applied, or once a handle has been
    dragged past every point). This full-in/full-out decision is itself made without touching the
    pool's points at all: `TreeStore.visible_pool_z_bounds()` answers it from each pool's measured
    Z range, so on the exactly-right-after-Edit-entry case (and any pool a dragged handle has fully
    cleared) the `xyz[idx, 2]` gather and the boolean `inside` mask are never built in the first
    place, not just their empty-side upload (docs/height_clip_edit_polish_plan.md §3.3/§4.4.2 —
    before this, the gather/mask were built for every pool on every commit regardless of whether
    the split actually did anything). The comparison casts the band's `z_min`/`z_max` to the
    pool's own `xyz.dtype` first, since comparing against a raw Python `float` (effectively
    float64) can disagree with the normal `>=`/`<=` path at the exact boundary point for a
    float32 pool (§4.3).
    Re-running the split on every drag tick would visibly stutter a multi-million-point drag.
    So `RangeSlider.sig_moved` (every tick) only ever reaches
    `sig_height_range_preview`/`_on_height_range_preview` (plane-only, cheap, LOD-rendered per
    above); the split-triggering `sig_height_range_committed`/`_on_height_range_committed` fires on
    `RangeSlider.sig_released` (mouse up) or on a 150ms single-shot `QTimer` inside
    `HeightClipBar` that only arms while `RangeSlider.is_dragging()` is `False` — **a mouse button
    held down with no further movement no longer fires it** (see the `ui/height_clip_bar.py`
    section above for why the earlier "a continuous drag never lets that timer fire" claim here
    was wrong: it was true only while the pointer kept moving, not while the button was simply
    held still, which is a very ordinary way to pause mid-drag,
    docs/height_clip_slider_perf_plan.md §2.5/§3.3/§4.2). The keyboard path (← → Home End, no
    release event at all) still gets picked up by the timer once movement stops — that's the
    timer's one remaining job. `_on_height_range_committed` just updates `self._height_edit_range`
    and calls `_redraw()` (which takes the `_redraw_height_edit` branch again, now ending in
    `scene.request_update()` rather than `flush_to_screen()` — there is no progress dialog over
    this path, so nothing needs the paint to finish synchronously,
    docs/height_clip_slider_perf_plan.md §4.4.3).
  - `commit_layers()`'s **sticky stride** (see "Scene layer convention" below) is deliberately left
    alone here: entering Edit roughly doubles the total visible point count (inside + outside
    layers together), which can push `total` over `_stride_basis` and raise the stride — that's
    the intended LOD behavior, not a bug, and it settles back down 400ms after Edit exits via the
    existing `_on_stride_settle` timer with no Height-Clip-specific code needed. A drag itself is
    drawn from the LOD (`INTERACTIVE_BUDGET`) buffer regardless of this stride bookkeeping — see
    the overlay-interaction LOD note above.

### Export

"Export LAS" button (in `LeftPanel`, below "Import LAS", icon `ti-file-export.svg`) →
`sig_export_las` → `MistApp._on_export_points`:

Export is a **pure file operation, independent of the memory model**: it reads the project
folder's npy files directly (through the catalog's path resolution, v3 §10.2), so an individual
can be exported while its source has never been loaded. It exports what is *on disk* for the
current generation, which under auto-save is always the latest edit — there is no unsaved-changes
confirmation before exporting.

- If `meta.sources` and `meta.trees` are both empty (or no project is open), warns and returns.
- Otherwise opens `ExportSelectionDialog.get_selected_ids` (`ui/export_dialog.py`), which lists
  every source and every individual (each with its color swatch, all checked by default) plus
  a tri-state select-all checkbox on each section header, and returns
  `(selected_source_ids, selected_tree_ids)` or `None` if cancelled.
- If both selected-id lists are empty, warns and returns.
- Otherwise prompts for an output folder via `QFileDialog.getExistingDirectory`.
- For each selected `source_id`, reads the current generation's `assignment.npy` via
  `project_store.load_source_assignment(folder, meta, source_id)`, takes `== 0`, gathers those
  rows from `raw/sources/<sid>/xyz.npy` via `load_source_xyz(..., mmap=True)` (1M-row chunks) —
  independent of load state and of `clip_mask`/`tree_visible`/`source_visible`/`height_range` —
  and writes them via
  `core.las_io.save_las(folder / "sources" / f"{Path(meta.sources[sid].name).stem}.las", xyz)`.
  Sources with zero unclassified points are skipped.
- For each selected `tree_id`, reads the current generation's `data/trees/<tid>/<ref>/` arrays
  via `project_store.load_tree_arrays(folder, meta, tree_id)` as-is (no source file is opened)
  and writes them via
  `core.las_io.save_las(folder / "trees" / f"{meta.trees[tid].name}.las", xyz)`.
  Individuals with no points are skipped.
- Output LAS files contain only xyz (no intensity/other attributes, matching what is stored);
  tree filenames are the individual name as-is (no sanitization).

### Progress / busy dialogs

Long-running operations show a modal `QProgressDialog` (no cancel button) so the UI does not look
frozen:
- `_on_import_las` uses a **determinate** dialog that advances per file (via
  `TreeStore.import_las_files`'s `on_file` callback) and per chunk within a file (via its
  `on_progress` callback, forwarded from `project_store.import_las_to_npy`). `_open_project` no
  longer needs one — it only reads `project.json` and one catalog.
- `MistApp._show_busy(message)` creates an **indeterminate** (range 0–0) "Working" dialog and is
  used by polygon-selection projection, Hide clipping, Undo/Reset, Create Tree, load/unload, and
  Export. `_on_create_tree` reuses its own busy dialog for the auto-save that follows
  `create_tree` (via `dlg.setLabelText("Saving...")`) rather than closing it and opening a second
  one — closing and reopening would flash visibly on every individual creation.

All of these call `QApplication.processEvents()` to repaint, and the caller is responsible for
`dlg.close()` when done.

### Scene layer convention

`MistApp._redraw()` is the single place that turns `view_state["visible_indices"]` +
`self._selected` into Vispy `Markers` layers, tracked in `PointCloudScene._markers` by string id:
- `src:<source_id>` — non-selected points of that source's unclassified pool (color from
  `TreeStore.source_colors[source_id]`, or `HIGHLIGHT_COLOR` white when that source is highlighted)
- `tree:<tree_id>` — non-selected points of that individual's pool (color from
  `TreeStore.tree_colors[tree_id]`, or `HIGHLIGHT_COLOR` white when that individual is highlighted)
- `sel` — all currently-selected points, combined into a single layer regardless of pool
  (`SELECTED_COLOR`)

`_redraw` is a plain loop over `visible_indices`: one `set_layer(layer_id(key), ...)` per pool,
with the selection subtracted by mask indexing. **The pools are already the buckets**, so the old
per-source `argsort` + `np.unique` bucketing and the cross-source `vstack` are gone (docs §12.1);
only the `sel` layer still concatenates (it is one layer by convention).

`commit_layers()` は GPU アップロードを予約するだけで、画面に出るのは `flush_to_screen()`
（＝`paintGL`）のとき。重い再描画を進行中ダイアログで覆いたい経路は `_redraw()` を呼んだ
時点で描き終わっている（docs/load_progress_plan.md）。

**Interaction LOD (dual pre-uploaded buffers, CloudCompare-style)** — display-only; selection/
clip/export read TreeStore, never the display layers. `set_layer()` only *registers* a layer's
content; `commit_layers()` (called once at the end of `_redraw`, after all `set_layer` calls —
mandatory) uploads each layer into **two** `Markers` sets with a global stride
`step = ceil(total_visible / budget)`: a static set capped at `STATIC_BUDGET` (8M, idle
display + VRAM cap) and a LOD set capped at `INTERACTIVE_BUDGET` (1M, shown during
interaction). Both budgets are constants at the top of `ui/scene.py`, and their defaults are
**sized for integrated-GPU machines (no dedicated GPU)** — raise them for stronger GPUs. When
`total <= INTERACTIVE_BUDGET` no LOD buffers are created at all (`_lod_needed=False`).

**LOD is not a single boolean** — it's held by a **set of holders**, `PointCloudScene._lod_holders`
(`"camera"` / `"wheel"` / `"anim"` / `"overlay"`, docs/height_clip_slider_perf_plan.md §4.1).
`_lod_active` is a read-only property (`bool(self._lod_holders)`) kept for the readers that only
care whether LOD is active at all (`_apply_layer_visibility()`, the single place visibility is
decided: `_active_layers` × `_lod_active` × `_lod_needed`). `_enter_lod(holder)`/`_exit_lod(holder)`
add/discard from the set and only call `_apply_layer_visibility()` on an empty↔non-empty
transition, so two holders overlapping (e.g. rotating the camera while also holding the height-clip
slider) costs nothing extra and — critically — **the scene doesn't drop out of LOD until every
holder has released**, even though each holder enters/exits independently:
- `"camera"` — left/right drag, via `_on_mouse_press`/`_on_mouse_release`
- `"wheel"` — wheel zoom, via a `mouse_wheel` subscription + 0.3 s one-shot `Timer`
  (`_on_wheel_lod_timeout` now unconditionally calls `_exit_lod("wheel")` — the old
  `if not self._dragging:` guard that used to protect a still-active camera drag is gone, because
  that protection is now automatic: `"camera"` is a separate holder in the same set, so an active
  drag alone keeps `_lod_holders` non-empty regardless of what `"wheel"` does)
- `"anim"` — the `set_camera_center` pivot-recenter animation
- `"overlay"` — **the only holder vispy itself can't detect.** `PointCloudScene.
  begin_overlay_interaction()`/`end_overlay_interaction()` are the public entry point a Qt-child
  overlay widget (currently just the Height Clip bottom bar) must call explicitly, because that
  widget's mouse events are consumed by Qt before they ever reach `canvas.events.mouse_*` — the
  three camera-side entries above are all wired from vispy's own mouse events and would never see
  a drag that happens entirely inside a child `QWidget` stacked on `canvas.native`
  (docs/height_clip_slider_perf_plan.md §2.2). `MistApp._on_height_interaction_toggled` is the one
  caller today, itself driven by `HeightClipBar.sig_interaction_started`/`sig_interaction_finished`
  (relayed through `LeftPanel.sig_height_interaction_toggled`) — see "Height clip" above and the
  `ui/height_clip_bar.py` section for how that pair is kept balanced (release / debounce-timeout /
  `hideEvent` / `_on_height_edit_toggled(False)`'s insurance call, all idempotent).

Camera/overlay interaction flips between the two `Markers` sets with `.visible` only — zero
uploads during interaction, so drag start/stop has no hitch (hidden visuals are skipped early in
vispy's draw traversal). `commit_layers` skips re-uploading a layer when xyz/color/size *and both
strides* match the previous upload (cache includes the steps, so crossing a budget threshold
correctly re-uploads everything). This differs from the removed `MAX_DISPLAY_POINTS` decimation
deliberately: decimation only during interaction, full quality (up to `STATIC_BUDGET`) when idle,
and buffers are pre-uploaded rather than re-sliced per redraw.

**Sticky stride** (`docs/visibility_toggle_perf_plan.md` §4.2/§4.3) — `static_step`/`lod_step`
are no longer derived from "total visible points right now"; they're derived from
`PointCloudScene._stride_basis`, the total that last decided them. `commit_layers()` only
**raises** the basis (`if total > self._stride_basis: self._recompute_strides(total)`) — hiding
a pool (a lower `total`) never moves the stride, so `total / static_step <= STATIC_BUDGET` and
`total / lod_step <= INTERACTIVE_BUDGET` stay true (invariant S) purely because
`_stride_basis >= total` is maintained. Lowering the basis (and thus re-quantizing to a finer
stride) only happens in `_on_stride_settle()`, a one-shot `Timer` (`STRIDE_SETTLE_SEC` = 0.4s)
that `commit_layers()` restarts on every call (guarded by `_settling` so the settle's own
`commit_layers()` call can't re-arm itself) and that only fires when the drop clears a hysteresis
band (`total * STRIDE_SETTLE_RATIO <= _stride_basis`, i.e. visible points fell to at most half
the basis) — it repaints via `request_update()` (`canvas.update()`, async), never
`flush_to_screen()`. Net effect:
toggling a loaded pool's eye icon on/off never changes the stride, so it never forces the
"every remaining layer gets re-uploaded because `lod_step` moved" cascade described above.

**Invariant V and the three-tier redraw cache** (`docs/visibility_toggle_perf_plan.md` §4.1/§4.4)
— `TreeStore.pool_xyz(key)` results, `view_state["clip_mask"][key]`, and `MistApp._selected[key]`
are only ever **replaced**, never mutated in place; a change always swaps in a new array object
(`mask = mask.copy(); mask[...] = ...; clip_mask[key] = mask`, not `mask[...] = ...`). This makes
"did this array's content change since last time?" answerable with a single `is` check, and three
caches stack on top of it so a pure visibility toggle costs a handful of dict lookups instead of
walking every loaded point: `TreeStore._vis_cache` (key → `(xyz, mask, height_range, idx)`) skips
re-running `np.flatnonzero` in `_update_visible_indices()` when `xyz`/`mask` are `is`-identical to
last time; `MistApp._draw_cache` (layer_id → `(indices, sel_mask, pts, sel_pts)`) skips the
`xyz[indices]` gather in `_redraw()` under the same `is` test (and when there's no selection and
no clip/height filter at all, `pts` is `xyz` itself — zero copy); `PointCloudScene._layer_cache`
checks `cached[0] is xyz` *before* falling back to `np.array_equal(...)` in `commit_layers()`, so
a cache hit costs one pointer comparison instead of an O(N) element-wise scan. All three are
per-`PoolKey`/layer-id dicts with no size cap (bounded by loaded-pool count); entries are dropped
on `unload_source`/`unload_tree`/`unassign_tree` (`_vis_cache`), on a pool no longer being in
`_redraw()`'s candidates (`_draw_cache`), and wholesale on `reset_clip()` / project close.

`clear_all_layers()` / `set_layer()` + `commit_layers()` / `discard_all_layers()` are the only
ways layers should be manipulated; don't reach into `_markers`/`_lod_markers` directly from
`main.py`. `discard_all_layers()` is for closing a project only — unlike `clear_all_layers()`
(which just hides layers so a same-project redraw can reuse the `Markers` instances and
`_layer_cache`), it also clears `_layer_cache` and detaches every `Markers` (`parent = None`),
since otherwise the point arrays stay referenced from the scene side even after `TreeStore` is
dropped (docs/project_open_close_plan.md §2.4). The rotation-pivot gizmo (`_center_marker` + axis lines +
circles) and the height-clip preview planes (`_height_planes`) are separate Vispy visuals, not
part of `_markers`. Both hold their own `order`/`depth_mask` GL state rather than inheriting
`_markers`' defaults — the gizmo and polygon-selection line explicitly restore
`depth_mask=True`, and the preview planes are the one visual with `order=HEIGHT_PLANE_ORDER` and
`depth_mask=False` (see "Height clip" above) — and the one reason `_restore_depth_mask` exists.

### Camera

`ui/scene.py` defines `_PanRightCamera(scene.cameras.TurntableCamera)` which remaps right-drag
to panning (computed manually from azimuth/elevation) while left-drag remains the default
turntable rotation. Left-click/right-click are also overloaded for polygon-selection vertex
add/confirm when in polygon mode — `view.camera.interactive` is toggled to avoid conflicts.

**View presets & Zoom to Fit** (`docs/view_preset_plan.md`) — the left panel's View group has 7
preset buttons (Top/Bottom/Front/Back/Left/Right/Iso) plus Fit, above "Set Center". The pure math
(no vispy/PyQt import, so it's covered by the pytest suite) lives in `ui/camera_fit.py`:
`VIEW_PRESETS` (name → `(azimuth, elevation)`), `camera_basis` (screen-space right/up/forward for a
given azimuth/elevation), and `fit_camera` (bbox + orientation + fov + aspect → `(center,
distance)`). The key fact this all rests on: for `Base3DRotationCamera`, the vertical field of view
is **always fixed at `fov`** (45°) — `camera.distance` is the *only* thing that decides how much of
the scene is visible, since near/far/the projection are derived from it. So "fit" is purely a
distance calculation, not a projection change — orthographic-on-Top is deliberately out of scope
(§6, dividing by `tan(fov/2)` when `fov=0` would blow up, and it would also break `world_to_screen`'s
`W > 0` back-face test).
- `PointCloudScene.set_view_preset(name, bbox=None)` sets `azimuth`/`elevation` to the preset (roll
  stays 0). With no `bbox` it **only reorients** — `camera.distance` is untouched, so clicking
  Top/Front/etc. never changes zoom level. Passing a `bbox` additionally fits (not used by the
  preset buttons today, since the manual-test spec requires distance to stay put on a bare preset
  click, but the parameter exists for a future "preset + fit" affordance).
- `PointCloudScene.zoom_to_fit(bbox)` keeps the current orientation and calls the shared internal
  `_apply_camera(center, distance)`, which sets `camera.center`/`camera.distance` and — this is easy
  to forget — `camera.scale_factor = 2 * distance * tan(fov/2)`, matching vispy's own relationship
  between the two; `_PanRightCamera._update_pan`'s Shift-drag translate speed reads `scale_factor`,
  so skipping this sync leaves pan speed stale after a fit. `_apply_camera` also calls
  `hide_pick_label()` (canvas-fixed, so it drifts once the camera moves) and refreshes the rotation
  gizmo if it's visible (its radius is `camera.distance`-relative).
- `fit_camera`'s degenerate cases: `bbox=None` → `None` (no-op, nothing loaded); a single point
  (all-zero extent) → returns the center but `distance=None`, and the caller (`_fit` in
  `ui/scene.py`) keeps `camera.distance` as-is rather than inventing one; `aspect <= 0` (asked before
  the viewbox has ever been laid out) is treated as `1.0`.
- `MistApp._fit_bbox()` is what both the preset buttons and Fit actually get their bbox from when a
  `bbox` is wanted — `TreeStore.visible_bbox()` (loaded **and** eye-on pools only) falling back to
  `loaded_bbox()` then `project_bbox()`, so Fit still does something sane if every pool's eye is
  toggled off. `visible_bbox()` (`core/tree_store.py`, next to `loaded_bbox()`) unions the catalog's
  cached per-object bboxes for `source_visible`/`tree_visible` pools — like `loaded_bbox()`, it never
  reads a single `.npy`, which means it's the *pool's* full extent, not what `clip_mask`/
  `height_range` currently leave visible; the frame can be a little larger than the actual drawn
  points, an accepted tradeoff for staying O(loaded objects) instead of O(points).
- `MistApp._on_view_preset`/`_on_zoom_fit` both bail out when `PointCloudScene.is_pick_mode_active`
  (a read-only property over the private `_polygon_mode`/`_center_pick_mode`/`_identify_mode` flags,
  so `main.py` never pokes scene internals directly) — moving the camera mid-polygon-selection would
  desync the drawn vertices' screen coordinates from the point cloud; Esc out of the pick mode first.
- `PointCloudScene.reset_camera` no longer exists — `_refresh_view_bounds` calls
  `scene.zoom_to_fit(loaded_bounds or bounds)` instead, which is a strict upgrade over the old
  mean-position/longest-edge heuristic (that ignored aspect ratio and orientation entirely).

"Set Center"/"Set Pivot" button → `start_center_pick_mode()`: the next left-click calls
`MistApp._on_center_pick(screen_pt)`, which shows `_show_busy("Searching...")`, finds the nearest
visible point via the same `MistApp._pick_nearest_visible(screen_pt)` helper "所属確認 (Identify)"
above uses (`TreeStore.view_state["visible_indices"]`, keyed by PoolKey, within
`CENTER_PICK_RADIUS_PX` — the fast box/plane search of docs/identify_speed_plan.md §4, not a
per-pool `world_to_screen` scan), closes the dialog, and **then** calls `set_camera_center()`,
which animates `view.camera.center` to the picked point over ~0.3 s (smoothstep eased, via a 60 fps
`Timer`) — the dialog is closed before starting the animation so the modal doesn't visibly delay
it. While the camera is being rotated, a yellow rotation-pivot gizmo (center dot + colored XYZ axis
segments + three axis-aligned circles, sized relative to `camera.distance`) is shown at
`view.camera.center` (CloudCompare-style); it's hidden again on mouse release and during
polygon/center-pick mode.

`PointCloudScene.world_to_screen(world_pts)` returns `(canvas_xy, valid)`, not just `canvas_xy`:
perspective projection gives points behind the camera a negative homogeneous W, and dividing by a
negative W flips the projected position into the visible screen rect, which used to let
behind-camera points get falsely picked up. `valid` is `True` only where `W > 0`. Its one
remaining caller is `MistApp._on_polygon_selected` (polygon hit-test, via `_select_in_polygon`'s
equivalent `w > 0` check), which AND/masks its candidate points with `valid` before taking the
inside match, so points currently outside the camera's forward view can no longer be selected.

`_on_center_pick` (pivot pick) and `_on_identify_pick` (identify pick) no longer call
`world_to_screen` — both go through the shared `MistApp._pick_nearest_visible` helper
(docs/identify_speed_plan.md §4), which reimplements the same "camera-front point, nearest to the
click" contract as a set of linear inequalities on world coordinates
(`core.picking.pick_planes`/`nearest_on_screen`) instead of projecting every candidate point to
screen space first. That contract is still `w > 0` under the hood — §4.1 of the plan shows the
four inequalities imply `w >= 0` automatically (no separate check needed) — and the 2,200-trial
cross-check in the plan (§4.5) confirms the two approaches never disagree, including for points
directly behind the camera. `world_to_screen` itself is **unchanged and kept** as the reference
implementation this contract is built from — see below.

Internally `world_to_screen` projects with the composed 4×4 matrix from
`screen_projection_matrix()` (one matmul, no per-link ChainTransform intermediates), verified per
call against the chain transform on a ≤1024-point sample (`verify_projection_matrix`). This is the
only projection path (docs §12.3, phase 4) — `_map_via_chain` is kept only as the verification
reference, never as a fallback; on mismatch `world_to_screen` raises `ProjectionMismatchError`
(from `ui/scene.py`) instead of silently switching implementations. `_pick_nearest_visible` uses
`screen_projection_matrix()`/`verify_projection_matrix()` directly rather than calling
`world_to_screen` (it needs the raw matrix for `core.picking.pick_planes`, and only ever verifies
it once per click across all pools, not once per pool — see "所属確認 (Identify)" above); it
raises the same `ProjectionMismatchError` on a mismatch, and `_on_center_pick`/`_on_identify_pick`
catch it to show an error dialog and abort the pick, same as before. `world_to_screen`'s own API is
unchanged — `(canvas_xy, valid)` — and `valid`'s `W > 0` semantics are unchanged too.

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
| `Space` | Start (polygon select) | `self.panel._btn_polygon.click()` — uses the button so the red active-state highlight and the "load a source or individual first" guard both apply |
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
