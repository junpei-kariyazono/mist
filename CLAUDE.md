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
`_open_project` after the window is shown). Otherwise use the "Open Project" button to
pick or create a project folder, then "Import LAS" to add `.las`/`.laz` source files to it.
Importing does **not** display anything — right-click a row in the right panel and choose
ロード to bring a source or individual into the 3D view (see "Lazy loading").

Dependencies are pinned in `requirements.txt` (`PyQt5`, `vispy`, `numpy`, `laspy`) and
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
                  which never materialises the whole cloud in RAM (docs §11.3)
  project_store.py - the only module that reads/writes the project folder (project.json
                  json_version:2 + Sources/NNNN/*.npy + Trees/NNNN/*.npy). Every write goes
                  through "temp file → fsync → os.replace" (docs §7.3), optionally deferred
                  into a CommitContext (see "Multi-file commit (manifest)") so several files
                  land in one atomic step. Also holds import_las_to_npy, the invariant
                  validators (validate_light/deep), summary recomputation, and the two repair
                  directions (see "Validation and repair")
  tree_store.py - TreeStore: the in-memory model — two disjoint point pools (unclassified
                  per source / classified per individual), their visibility & clip state,
                  and the pending edits to be written back on save
  format_utils.py - GUI-independent display helpers used by the right panel: format_point_count
                  ("5.2M pt"-style formatting), clamp_height_range (docs §11.4), filter_names
                  (the project panel's individual search box). No Qt import, so it's covered by
                  the pytest suite alongside the rest of core/.
ui/
  left_panel.py - LeftPanel: left sidebar. Buttons outside the "Selection & Clip" group are
             QPushButton with icon-left (Open Project / Save Project / Import LAS / Export LAS /
             Verify / Repair, plus a "ビュー操作" group with the "Set Center" pivot button — it
             relabels to "Set Pivot" once reset — and an "Identify Point" button below it, see
             "所属確認 (Identify)"). "Export LAS" opens `ExportSelectionDialog` via
             `sig_export_las` → `MistApp._on_export_points` (see "Export"). "Verify / Repair"
             emits `sig_repair_requested` → `MistApp._on_repair_requested` (see "Validation
             and repair").
             "Selection & Clip" group uses QToolButton (icon-above, label-below, 54 px tall, 2-column
             layout with QSizePolicy.Ignored for equal widths): Start / Deselect, Hide / Invert,
             Undo / Reset, Create Tree. "Hide" emits sig_hide_selected (hide the selected points)
             and "Invert" emits sig_invert_selection (invert the current selection); "keep only the
             selection" is done as Invert→Hide. Module-level _svg_icon() / _png_icon() helpers
             load Tabler SVG and custom PNG assets respectively. Communicates upward only via pyqtSignal.
  right_panel.py - RightPanel: right sidebar, 2 groups × 2 sections (docs §11.1), stacked in a
             QSplitter of QSplitters so both the group split and each group's Source/Tree split
             are independently resizable:
             - "プロジェクト" group (`_make_project_group`) — reads only the `project.json` cache
               (`update_project_sources` / `update_project_trees`), so unloaded rows still show
               point count / unclassified% / a `_load_status_dot` (green=loaded, gray=not). No
               eye/lock/color here (docs §11.2). Row right-click is the ロード/アンロード menu
               (`_show_load_menu` → `sig_source_load_requested` / `sig_tree_load_requested`).
               The Source section keeps the original Name/Prog. header-click sort; the Tree
               section has a search box (`_tree_filter`, filters via `core.format_utils.filter_names`)
               since individuals can number in the hundreds. Tree rows use `_InlineEditLabel` for
               double-click rename (`sig_tree_renamed`) — rename only touches `project.json`
               (§7.5) so it works whether or not the individual is loaded.
             - "ロード済み" group (`_make_loaded_group`) — the original single-list Source/Tree
               UI (`update_loaded_sources` / `update_loaded_trees`), unchanged in row content
               (_LockToggle, _EyeToggle, _ColorSwatch, name, and the Source rows' unclassified%),
               but now only ever receives rows for pools that are actually loaded (the caller in
               `main.py` filters by `is_source_loaded`/`is_tree_loaded`/`loaded_sources`/
               `loaded_trees` before calling) — no more dimmed/unloaded rows or load-menu here.
               eye/lock/color/rename/highlight all live here; Tree rows also support the same
               double-click rename as the project panel. Each section's header keeps its own
               _EyeToggle to show/hide everything in that section at once (see "Color
               customization"). The LAS export button lives in `LeftPanel`, not here (see "Export").
             Highlight signals (`sig_source_highlighted` / `sig_tree_highlighted`) carry
             `int | None` directly (`pyqtSignal(object)`) rather than the old `id>=1 / -1`
             sentinel, so `MistApp` no longer needs its own `sid >= 1` decode (docs
             implementation_plan.md carryover note).
  widgets.py - shared UI helpers (_ColorSwatch, _show_palette_popup, _EyeToggle, _LockToggle,
             _load_status_dot, _stretch_name_label, _load_icon, _load_svg_icon, _make_list_row,
             _clear_layout, _make_separator, _ClickableLabel, _ClickableRow, _InlineEditLabel)
             used by both side panels. _load_svg_icon uses QSvgRenderer + CompositionMode_SourceIn
             to colorize Tabler SVG assets. _ClickableRow is the QWidget each list row is built on
             (`_make_list_row`); clicking empty space in the row (outside the lock/eye/swatch/label
             children, which consume their own clicks) also fires the row's `clicked` signal, used
             for highlighting. _load_status_dot is the small green/gray dot the project panel uses
             to show load state per row.
  export_dialog.py - ExportSelectionDialog: modal dialog (shown from LeftPanel's "Export LAS"
             button) listing every source and individual with checkboxes + color swatches
             and "全選択"/"全解除" buttons; returns the selected source_ids/tree_ids
  scene.py - PointCloudScene: Vispy SceneCanvas wrapper, polygon-selection & camera-center-pick
             mouse handling, world-to-screen projection, rotation-pivot gizmo, and the
             height-clip preview planes. set_layer caches each layer's (xyz, color, size) and
             skips re-uploading identical data.
tests/    - pytest suite for core/ (no GUI). conftest.py builds a small synthetic project on
            disk; test_tree_store.py covers the two-pool model, test_format_utils.py the
            format_utils.py helpers, test_*.py the persistence layer.
```

### Lazy loading (two pools)

Point clouds are **not** all resident. Opening a project reads `project.json` only; the 3D view
starts empty and each source/individual is loaded on demand (docs/data_structure.md §6). A point
lives in exactly one of two pools, and the pools never intersect (invariant 11):

- **unclassified pool**, per source — `TreeStore.loaded_sources[sid] = SourcePool(xyz, local_id)`,
  holding only the points whose `assignment == 0`
- **individual pool**, per individual — `TreeStore.loaded_trees[tid] = TreePool(xyz, source_id,
  local_id)`, i.e. `Trees/<tid>/`'s three arrays as-is

There is no in-memory `assignment` array: pool membership *is* the assignment. Each pool carries
the `local_id` (and the individual pool also the `source_id`) needed to write the assignment back
on save, which is why **an individual can be re-segmented without its source being loaded**.

Everything that spans both pools is keyed by a **PoolKey** — `("src", source_id)` or
`("tree", tree_id)` — including `self._selected` in `main.py`, `visible_indices`,
`selectable_indices`, `clip_mask` and the clip history. `tree_store.layer_id(key)` maps a
PoolKey to the scene layer name (`"src:1"` / `"tree:12"`), so the layer naming is unchanged.

- **Load a source** (`TreeStore.load_source`) — reads `assignment.npy`, applies any unsaved
  `pending` for that source (otherwise points already moved to an individual would reappear as
  unclassified and break invariant 11), takes `== 0` as `local_id`, and gathers those rows out of
  `xyz.npy` via `mmap_mode="r"` in 1M-row chunks, so the whole file is read from disk but only the
  unclassified points stay in RAM.
- **Load an individual** (`load_tree`) — reads `Trees/<tid>/{xyz,source_id,local_id}.npy`.
- **Unload** — drops the pool, its `clip_mask` entry and the clip history. Unloading a source
  with unsaved `pending` shows a "this won't lose data, continue?" confirmation (`_on_source_load_
  requested` in `main.py`, docs §11.5) — its `pending` survives and is still written on the next
  save. Unloading a **dirty** individual raises `ValueError` and is refused by
  `_on_tree_load_requested` with a "save first" dialog — the individual pool is the only copy of
  that change (docs §11.5).
- Load/unload requests come from the right panel's **プロジェクト** group row context menu
  (`sig_source_load_requested` / `sig_tree_load_requested`, both `(id, load: bool)`) — see
  "right_panel.py" above. The **ロード済み** group never offers load/unload, only display control.

Loading or unloading changes pool row numbers, so `MistApp._after_load_change` clears the
selection, refreshes both lists, and resets the camera only when the first pool is loaded into an
otherwise empty scene.

### Project persistence

A project folder has this layout (json_version: 2, docs/data_structure.md §2–§3):

```
<project_folder>/
├── project.json          {"json_version":2, "next_source_id", "next_tree_id",
│                          "sources": {"1": {name, n_points, n_assigned, bbox}},
│                          "trees":   {"1": {name, n_points, sources:{sid:count}, bbox}}}
├── Sources/0001/xyz.npy        (N,3) float64  immutable, fixed at import
│              /assignment.npy  (N,)  int32    0 = unclassified, n>0 = individual n
└── Trees/0001/xyz.npy          (M,3) float64  copy of the source rows (cache)
           /source_id.npy       (M,)  uint16   originating source (≥1)
           /local_id.npy        (M,)  int32    row index inside that source
```

`core/project_store.py` is the only module that touches this layout. Every write is
"temp file → fsync → `os.replace`"; nothing is overwritten in place and `mmap_mode="r+"` is never
used for writing (docs §7.2/§7.3). `mmap_mode="r"` *is* used for reads. A write that needs to land
together with other writes goes through a `CommitContext` instead of replacing immediately (see
"Multi-file commit (manifest)"). **Colors and view_state (visibility/lock/clip) are still not
persisted** — they are reassigned from `PALETTE_COLORS` and default flags on every open (docs §3.2).

**Old-format projects are not supported.** `load_project_json` raises
`UnsupportedProjectVersionError` when `json_version` is missing or unknown, and
`_open_project` shows an error dialog and aborts (docs §9). There is no migration path.

- "Open Project" → `MistApp._on_open_project` picks/creates a folder and calls
  `_open_project(folder)` → `TreeStore.open(folder)`. `TreeStore.open` first calls
  `project_store.recover_commit(folder)` to finish or discard any interrupted save/import (see
  "Multi-file commit (manifest)"), then reads `project.json` only (or creates an empty one for a
  fresh folder). **No point data is read and nothing is loaded** — the lists fill from the json
  cache and the 3D view stays empty until something is loaded. `_open_project` then runs
  `MistApp._verify_project_on_open` (see "Validation and repair") before refreshing the panels.
- "Import LAS" → `MistApp._on_import_las` requires `self.project_folder`, then opens one
  `CommitContext` for the whole batch and for each file calls
  `project_store.import_las_to_npy(path, Sources/NNNN/, ctx=ctx)`, which streams laspy chunks
  straight into an `open_memmap`-allocated tmp file (peak RAM = one chunk) and stages a zeroed
  `assignment.npy` in the same context. `TreeStore.add_source(name, n_points, bbox)` registers
  each file in `meta`; `save_project_json(..., ctx=ctx)` and a single `commit(ctx)` land the whole
  batch (all files' npy + `project.json`) atomically. **The import always finishes unloaded**
  (docs §11.3) — the new rows appear in the list, nothing appears in the 3D view. If any file
  fails, nothing in the batch is committed and `_open_project` re-opens the folder to resync memory
  with the (unchanged) disk state.
- "Save Project" → `MistApp._on_save_project` → `TreeStore.save()`, which opens one
  `CommitContext` and stages every write into it, still in npy-before-json order (docs §7.3):
  1. every `tid` in `dirty_trees` → `save_tree_arrays(..., ctx=ctx)` stages all three files wholesale
     (an individual is only ever edited while loaded, so memory holds all of its points, docs §7.1)
  2. every source in `pending` → read `assignment.npy`, scatter the recorded
     `(local_id array, tree_id)` edits into it, stage it via `save_source_assignment(..., ctx=ctx)`;
     `n_assigned` is recomputed. **This works for sources that are not loaded** (docs §7.2)
  3. `save_project_json(..., ctx=ctx)`, then a single `commit(ctx)` lands everything atomically,
     and `pending` / `dirty_trees` are cleared

  Renaming an individual writes `project.json` immediately **only when there are no unsaved
  changes**; otherwise the new name rides along with the next save, so the json summary can never
  get ahead of the npy files.

### Multi-file commit (manifest, docs §7.4)

A single save or import touches several files at once (each dirty tree's 3 files, each pending
source's `assignment.npy`, `project.json`), but `os.replace` is only atomic per file. Instead of
replacing each file as it's written, `project_store.CommitContext` collects `(tmp, final)` pairs
and `commit(ctx)` lands all of them behind **one** atomic step:

1. every write staged into the context (`_atomic_save_npy`/`_atomic_write_bytes` called with
   `ctx=...`) writes its tmp file under `<project_folder>/.commit/` and fsyncs it, without touching
   its final path yet — this also means a brand-new directory (e.g. a fresh `Sources/NNNN/`) is
   never created before the commit, so an interrupted import leaves no orphan directory (docs §11.3)
2. `commit(ctx)` writes `.commit/manifest.json` (the pair list) to a tmp file, fsyncs it, then
   `os.replace`s it into place — **this single replace is the commit point**
3. every pair is then replaced in turn via `_replace_with_retry` (a short retry loop, since
   `os.replace` can fail on Windows if another process has the file open), and `.commit/` is removed

`TreeStore.open` calls `project_store.recover_commit(folder)` before anything else, which is
idempotent and handles both interrupted cases: if `.commit/` exists but `manifest.json` doesn't,
the whole directory is discarded (**rollback** — nothing was committed); if `manifest.json` exists,
its pairs are replayed (**roll-forward** — replacing a pair is skipped if its tmp file is already
gone, so re-running a partially-applied manifest finishes it safely). Either way `TreeStore.save()`
and a batched `import_las_to_npy` end up all-or-nothing across a crash.

Every `_atomic_*`/`save_*`/`import_las_to_npy` function takes an optional `ctx: CommitContext`;
passing `None` (the default) keeps the old immediate "temp file → replace" behavior, which is what
the standalone helpers (`repair_*`, ad-hoc scripts, tests) still use when they don't need to bundle
several writes together.

### Validation and repair (docs §5, §7.6)

`project.json`'s `n_points`/`n_assigned`/`sources` map/`bbox` are caches, always safely
regenerable from the npy files (docs §4); `Sources/*/assignment.npy` and `Trees/*/` are each other's
source of truth and can rebuild one another, but only one direction can be trusted at a time.

- **`project_store.validate_light(folder, meta)`** checks invariants 1–4, 6, 9, 10 — json-summary
  vs. npy-length comparisons and small-array scans only, no `xyz.npy` reads. Each `ValidationIssue`
  carries `fixable_by_summary`: `True` when the npy files agree with each other and only the json
  cache is stale (invariants 1–4, when the underlying arrays' lengths already match each other);
  `False` when the npy data itself is inconsistent (invariants 6, 9, 10, or a length mismatch
  between sibling npy files). `validate_deep` additionally checks invariants 5 and 8 (full
  cross-reference against every `Sources/*/assignment.npy` and `xyz.npy`) — expensive, so it only
  runs when explicitly requested.
- `MistApp._verify_project_on_open` runs `validate_light` after every `_open_project`. If every
  issue is `fixable_by_summary`, it silently calls `project_store.recompute_summary` and re-saves
  `project.json` (status bar gets a one-line note); if any issue is not, it leaves the data alone
  and shows a warning dialog pointing at "Verify / Repair" — **nothing is auto-repaired** when the
  npy data itself is inconsistent.
- "Verify / Repair" (`LeftPanel.sig_repair_requested` → `MistApp._on_repair_requested`) runs
  `validate_project(..., deep=True)`, and if it finds issues, asks the user to pick a direction:
  `repair_trees_from_assignment` (assignment.npy is truth — rebuilds every `Trees/<tid>/`, using
  `recovered_<tid>` as the name for any tree_id that only appears in the npy) or
  `repair_assignment_from_trees` (Trees/ is truth — rebuilds every `Sources/<sid>/assignment.npy`
  from scratch). Both stage everything into one `CommitContext` and commit atomically.
  `repair_assignment_from_trees` refuses to write anything and raises `RepairConflictError` if two
  individuals claim the same `(source_id, local_id)` — that can't be resolved automatically.
  Repair is a pure disk operation (like Export), so `_on_repair_requested` re-opens the project
  afterward to resync memory with the repaired disk state, and it refuses to run while
  `TreeStore.has_unsaved_changes()` is true.

### Data model

`TreeStore` keeps two things: `meta` (the `project.json` catalogue, covering loaded *and* unloaded
items) and the loaded pools. All dicts are keyed by the integer `source_id` / `tree_id` issued by
`meta.next_source_id` / `next_tree_id` (monotonic, never reused); the string keys in
`project.json` are just JSON serialization.

- `TreeStore.meta: ProjectMeta` — `sources[sid] = SourceMeta(name, n_points, n_assigned, bbox)`
  and `trees[tid] = TreeMeta(name, n_points, sources{sid: count}, bbox)`. `source_names` /
  `tree_names` are read-only properties over it. The summaries are updated in memory as soon as an
  edit happens, so the panel's unclassified-% follows along before a save.
- `TreeStore.loaded_sources: dict[int, SourcePool]` — `xyz (M,3) float64` + `local_id (M,) int32`,
  only the points with `assignment == 0`.
- `TreeStore.loaded_trees: dict[int, TreePool]` — `xyz (K,3) float64` + `source_id (K,) uint16` +
  `local_id (K,) int32`.
- `TreeStore.pending: dict[int, list[tuple[np.ndarray, int]]]` — `source_id -> [(local_id array,
  new tree_id), ...]`, the assignment write-backs owed to disk. Appended by `create_tree` for both
  kinds of source (points taken from the unclassified pool and points stolen from another
  individual produce the same record shape).
- `TreeStore.dirty_trees: set[int]` — individuals whose `Trees/<tid>/` files must be rewritten.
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
  from that source are separate pools with their own flags.
- `TreeStore.view_state["height_range"]: tuple[float, float] | None` — feeds `visible_indices`,
  applied to both pools as an extra AND on Z. Not undoable.
- `TreeStore.view_state["selectable_indices"]: dict[PoolKey, np.ndarray]` — **secondary output**
  (what polygon selection reads): `visible_indices` minus locked pools. Recomputed in the same
  pass.
- `TreeStore.view_state["source_locked"] / ["tree_locked"]: dict[int, bool]` — feed
  `selectable_indices`. Locking leaves the points rendered but unselectable, and since "Hide" only
  ever subtracts selected rows, locking protects them from being hidden with no special-case code.
- `TreeStore.unclassified_percent() -> dict[int, float]` — computed from
  `meta.sources[sid].n_points/n_assigned`, so it answers for **unloaded** sources too.
- `TreeStore.project_bbox()` / `loaded_bbox()` — unions of the json-cached bboxes (no npy reads),
  used for the camera reset and the height-slider range.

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
  appears immediately as the `tree:<tid>` layer. Nothing is written to disk until Save.
- Creating an individual from an empty selection is allowed and leaves a 0-point entry; empty
  individuals are never auto-deleted (docs §13).
- `MistApp._refresh_tree_panel` is the single caller that rebuilds both Tree sections:
  `RightPanel.update_project_trees(tree_names, n_points, tree_loaded)` (all individuals, from the
  `project.json` cache) and `RightPanel.update_loaded_trees(tree_names, tree_colors, tree_locked,
  tree_visible)` (loaded individuals only — `main.py` pre-filters the dict to `loaded_trees`
  before calling). `sig_tree_visibility(tree_id, visible)` → `MistApp._on_tree_visibility` →
  `TreeStore.set_tree_visible`, resets `self._selected`, and refreshes the scene.
- Double-clicking a name label in **either** Tree list starts inline editing (`_InlineEditLabel`
  in `ui/widgets.py`): the label is replaced by a `QLineEdit` pre-filled with the current name.
  Enter or focus-out confirms the new name (emits `RightPanel.sig_tree_renamed(tree_id, new_name)`
  → `MistApp._on_tree_renamed` → `TreeStore.rename_tree`, plus an immediate
  `project_store.save_project_json` **only if there are no unsaved changes**); ESC cancels with no
  change. Empty or whitespace-only input is ignored. Rename only touches `project.json` (§7.5), so
  it works whether or not the individual is loaded — this is why both the プロジェクト and
  ロード済み Tree sections offer it (the design doc's §11.2 wording lists rename under both
  panels; rather than pick one, both stay wired to the same `sig_tree_renamed` → `TreeStore.
  rename_tree` path, so there is only one place the actual rename logic lives).

### 所属確認 (Identify)

A click-to-inspect pick mode that reports which source/individual a point belongs to, separate
from polygon selection:

- "Identify Point" button (`LeftPanel._btn_identify`) → `sig_identify_pick` →
  `MistApp._on_start_identify`: warns if nothing is loaded yet, otherwise calls
  `PointCloudScene.start_identify_mode()` and the button relabels to "Pick point... (Esc to
  cancel)" until a pick completes or is cancelled (`LeftPanel.reset_identify_button()`).
- The next left-click in the scene calls back `MistApp._on_identify_pick(screen_pt)`, which scans
  `TreeStore.view_state["visible_indices"]` (same candidate set the camera-pivot pick uses),
  projects each pool's candidate points via `PointCloudScene.world_to_screen` and finds the
  nearest one within `CENTER_PICK_RADIUS_PX` screen pixels.
  - **The winning PoolKey is the answer** — `("src", sid)` highlights the owning source,
    `("tree", tid)` the owning individual. There is no assignment array to consult (docs §6.1),
    which is the same highlight state the right-panel name-click highlighting uses
    (`RightPanel.set_highlight`).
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

- Each row in `RightPanel`'s **ロード済み** Source/Tree sections (built by `update_loaded_sources`/
  `update_loaded_trees`, populated with loaded pools only — see "right_panel.py" above) shows a
  `_LockToggle` lock button, an `_EyeToggle` visibility button, and a `_ColorSwatch` for
  `source_colors[source_id]` / `tree_colors[tree_id]`. Individual rows use `_InlineEditLabel` for
  the name (double-click to rename — see "Individual (tree) creation flow" above); source rows use
  `_ClickableLabel` (no rename). Neither section has a load/unload context menu — that lives on
  the **プロジェクト** group's rows instead (see "Lazy loading").
- Single-clicking a source or individual name in the ロード済み lists **highlights** it: the row
  gets a green background and that source's/individual's points are recolored white
  (`HIGHLIGHT_COLOR`) in the 3D view. `RightPanel` tracks `_highlighted_source_id`/
  `_highlighted_tree_id` (only one highlight at a time, across both lists), emits
  `sig_source_highlighted(source_id | None)` / `sig_tree_highlighted(tree_id | None)` — these
  signals are declared `pyqtSignal(object)` and carry the value directly (`None` = clear) rather
  than the old `id ≥ 1 / -1` sentinel, so there is no decode step duplicated between `RightPanel`
  and `MistApp` (docs implementation_plan.md carryover note) — `MistApp._on_source_highlighted` /
  `_on_tree_highlighted` just assign the incoming value to `self._highlighted_source_id`/
  `_tree_id` and `_redraw()`. Clicking the same name again toggles the highlight off. Highlight is
  view-only — never persisted, and the プロジェクト panel's rows don't support it (nothing to
  recolor for an unloaded pool). Row styling is composed in one place (`_apply_row_highlight`,
  driven by `_refresh_row_styles`): green background when highlighted.
- Clicking a swatch opens `_show_palette_popup` (a popup grid of the `PALETTE_COLORS`). The cell
  matching the row's current color (passed as `current=`) is marked with an × overlay (`_cross_icon`,
  drawn black or white depending on that cell's luminance) so the active color is identifiable.
  Picking a color emits `sig_source_color_changed(source_id, color)` /
  `sig_tree_color_changed(tree_id, color)` → `MistApp._on_source_color_changed` /
  `_on_tree_color_changed` → `TreeStore.set_source_color` / `set_tree_color`, then
  `RightPanel.update_loaded_sources` / `update_loaded_trees` (to refresh the swatch) and
  `_redraw()` (to recolor the points in the scene).
- Toggling a `_LockToggle` emits `sig_source_lock_changed(source_id, locked)` /
  `sig_tree_lock_changed(tree_id, locked)` → `MistApp._on_source_lock_changed` /
  `_on_tree_lock_changed` → `TreeStore.set_source_locked` / `set_tree_locked` (updates
  `view_state["source_locked"]`/`view_state["tree_locked"]` and recomputes
  `selectable_indices`). No redraw is needed since `visible_indices` is unchanged.
- Color changes are **runtime-only and never persisted** — `project.json` does not store colors,
  so reopening the project reassigns every source/individual its `PALETTE_COLORS`-by-id default
  (any manual swatch picks are lost). See "Project persistence" above.
- Each ロード済み section's header has its own `_EyeToggle` (`RightPanel._source_eye_all` /
  `_tree_eye_all`, initialized checked) that shows/hides every row in that section at once,
  independent of each row's individual `_EyeToggle`. Toggling it emits `sig_source_all_visible
  (visible)` / `sig_tree_all_visible(visible)` → `MistApp._on_source_all_visible` /
  `_on_tree_all_visible`, which call `TreeStore.set_source_visible`/`set_tree_visible` for every id
  in `meta.sources`/`meta.trees` (loaded or not — harmless for unloaded ids since their
  `view_state` entry isn't read until they're loaded) and then refresh `RightPanel`'s row toggles
  to match before redrawing. Neither handler calls `_refresh_view_bounds` — the height-clip Z
  range is deliberately **not** recomputed on an eye toggle (docs §11.4).

### Height clip

The "Height Clip" group in the side panel has Z min/Z max `QSlider`s (each with a label
showing the current value, internally scaled to integers via `HEIGHT_SLIDER_SCALE=100`) plus
"Apply" and "Reset" buttons. The two sliders clamp each other — moving the min
slider above the max slider's value (or vice versa) drags the other slider along to keep
min <= max.

- The slider **range** tracks `TreeStore.loaded_bbox()` — the Z extent of the currently loaded
  sources/individuals only, not the whole project (docs §11.4) — recomputed by `MistApp.
  _refresh_view_bounds` after project open/import/load/unload (never on an eye toggle, see
  "Color customization" above). `loaded_bbox()` merges the json-cached per-source/per-tree bboxes
  of just the loaded ids, so no npy is read.
  - If nothing is loaded (`loaded_bbox() is None`), `TreeStore.set_height_range(None)` is forced
    and `LeftPanel.set_height_clip_enabled(False)` disables the whole group (also done once at
    startup in `MistApp._setup_ui`, before any project is open).
  - Otherwise `core.format_utils.clamp_height_range(current, (z_lo, z_hi))` decides the sliders'
    **current value**: `None` (no filter applied) stays `None` — only the range end stops move;
    an applied range is clamped into the new bounds and collapses to `None` (filter lifted) if
    clamping would leave `z_min >= z_max`. `LeftPanel.set_height_bounds(z_min, z_max, current)`
    takes this clamped value as its optional third argument so the slider *handles* reflect the
    still-applied (clamped) filter instead of always snapping back to the full range.
- "Apply" → `sig_height_range_changed(z_min, z_max)` → `MistApp._on_height_range_changed` →
  `TreeStore.set_height_range((z_min, z_max))`, then clears `self._selected` and redraws.
- "Reset" → `LeftPanel._on_height_reset_clicked` emits `sig_height_range_reset` →
  `MistApp._on_height_range_reset` → `TreeStore.set_height_range(None)`, then clears
  `self._selected` and redraws; it also calls `set_height_bounds(*self._z_bounds)` to reset
  both sliders back to the full loaded-data range.
- While either slider is being dragged, `LeftPanel` emits `sig_height_range_preview(z_min, z_max)`
  → `MistApp._on_height_range_preview` → `PointCloudScene.set_height_clip_preview`, which draws two
  translucent `Plane`s (blue at z_min, orange at z_max) spanning the data's XY extent
  (`MistApp._xy_bounds`, still the whole **project**'s XY bbox, captured on open/import —
  §11.4 only narrows the Z slider range, not this preview plane extent). `_on_height_range_changed`/
  `_on_height_range_reset` call `scene.hide_height_clip_preview()` to remove them. The preview is
  purely visual — it does not change `visible_indices`.
- Since `_update_visible_indices` applies `height_range` to `visible_indices`, polygon
  selection, individual creation, and other `visible_indices`-driven features automatically
  respect the height clip with no extra wiring.

### Export

"Export LAS" button (in `LeftPanel`, below "Import LAS", icon `ti-file-export.svg`) →
`sig_export_las` → `MistApp._on_export_points`:

Export is a **pure file operation, independent of the memory model**: it reads the project
folder's npy files directly, so an individual can be exported while its source has never been
loaded (docs §1). The flip side is that it exports what is *on disk* — if
`TreeStore.has_unsaved_changes()`, it first asks for confirmation.

- If `meta.sources` and `meta.trees` are both empty (or no project is open), warns and returns.
- Otherwise opens `ExportSelectionDialog.get_selected_ids` (`ui/export_dialog.py`), which lists
  every source and every individual (each with its color swatch, all checked by default) plus
  "全選択"/"全解除" buttons, and returns `(selected_source_ids, selected_tree_ids)` or `None` if
  cancelled.
- If both selected-id lists are empty, warns and returns.
- Otherwise prompts for an output folder via `QFileDialog.getExistingDirectory`.
- For each selected `source_id`, reads `Sources/<sid>/assignment.npy`, takes `== 0`, gathers those
  rows from `Sources/<sid>/xyz.npy` (mmap, 1M-row chunks) — independent of load state and of
  `clip_mask`/`tree_visible`/`source_visible`/`height_range` — and writes them via
  `core.las_io.save_las(folder / "sources" / f"{Path(meta.sources[sid].name).stem}.las", xyz)`.
  Sources with zero unclassified points are skipped.
- For each selected `tree_id`, reads `Trees/<tid>/xyz.npy` as-is (no source file is opened) and
  writes it via `core.las_io.save_las(folder / "trees" / f"{meta.trees[tid].name}.las", xyz)`.
  Individuals with no points are skipped.
- Output LAS files contain only xyz (no intensity/other attributes, matching what is stored);
  tree filenames are the individual name as-is (no sanitization).

### Progress / busy dialogs

Long-running operations show a modal `QProgressDialog` (no cancel button) so the UI does not look
frozen:
- `_on_import_las` uses a **determinate** dialog that advances per file and is further driven per
  chunk by `project_store.import_las_to_npy`'s `on_progress` callback. `_open_project` no longer
  needs one — it only reads `project.json`.
- `MistApp._show_busy(message)` creates an **indeterminate** (range 0–0) "処理中" dialog and is
  used by polygon-selection projection, Hide clipping, Undo/Reset, Create Tree, load/unload,
  Save, Export, and Verify/Repair.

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
nearest visible point (`TreeStore.view_state["visible_indices"]`, keyed by PoolKey, within
`CENTER_PICK_RADIUS_PX`)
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
call against the chain transform on a ≤1024-point sample (`verify_projection_matrix`). This is the
only projection path (docs §12.3, phase 4) — `_map_via_chain` is kept only as the verification
reference, never as a fallback; on mismatch `world_to_screen` raises `ProjectionMismatchError`
(from `ui/scene.py`) instead of silently switching implementations, and callers (`_on_center_pick`,
`_on_identify_pick`) catch it to show an error dialog and abort the pick. The API is otherwise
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
