# MIST Developer Guide

This guide covers MIST's code layout and the on-disk project format (`json_version: 3`).
For building and releasing the installer / zip, see [Distribution](distribution.md).

The first part covers the code layout. **§1–§10 specify the project folder format.**
Code comments cite this guide as `developer_guide.md §4.1` (or `v3 §4.6`).
If you add or remove sections, update those references in the code and tests too.

---

## Code layout

```txt
MIST/
├── main.py              # MistApp: wires signals to TreeStore / the scene
├── crash_log.py         # per-run log file, excepthook, faulthandler
├── version.py           # the single definition of __version__
├── packaging/           # PyInstaller spec, Inno Setup script, icon / license generators
├── core/                # GUI-independent data handling and file I/O
│   ├── project_store.py # the only code that reads/writes the project folder (§1–§8)
│   ├── tree_store.py    # TreeStore: unclassified / tree pools, view state, unsaved edits
│   ├── las_io.py        # LAS export (xyz only)
│   ├── format_utils.py  # display formatting, Height Clip bar math
│   ├── panel_metrics.py # right-panel value column (Prog. / points / unclassified / distance)
│   ├── adjacency.py     # neighboring source / tree search (catalog bbox only)
│   ├── object_table.py  # Advance table rows
│   ├── cloud_distance.py # cloud-to-cloud nearest distance (C2C)
│   ├── text_match.py    # Advance name search
│   └── picking.py       # nearest visible point to a click
└── ui/
    ├── startup_splash.py # startup splash and QApplication creation (before heavy imports)
    ├── left_panel.py    # LeftPanel: buttons; only emits signals
    ├── right_panel.py   # RightPanel: Project / Loaded groups, context menus
    ├── project_tree.py  # project list (QTreeView + QStandardItemModel)
    ├── loaded_tree.py   # loaded list (lock / eye / swatch / Name / value)
    ├── scene.py         # PointCloudScene: Vispy 3D view, layers + LOD, picking, projection
    ├── height_clip_bar.py # HeightClipBar floated over the 3D view in Edit
    ├── camera_fit.py    # view presets / Zoom to Fit / axis compass math
    ├── axis_compass.py  # XYZ axis overlay at the bottom-right of the 3D view
    ├── widgets.py       # shared widgets, icon loaders
    ├── select_pane.py   # header bar + independently scrolling list pane
    └── *_dialog.py      # modal dialogs (new project, export, load neighbors,
                         # Advance table, loaded table)
```

In-memory model:

- Unclassified points and tree points live in two disjoint pools (source pool / tree pool).
- Each tree stores its points' origin `source_id` / `local_id`, so trees can be reclassified
  or exported **without loading their source**.
- Opening a project reads only `project.json` and the current catalog. Point arrays (`.npy`)
  are loaded on demand.

---

# Storage format (json_version: 3)

The store is **generational and reference-based**:

1. **Per-object versions.** Only edited sources / trees get a new version; the rest keep
   referencing their old one (§1, §3).
2. **Existing files are never rewritten.** A save only creates new files; the single commit
   point is replacing `project.json` (§4).
3. **Saving is automatic.** Every Create Tree writes a new generation.
4. **Two generations are kept** complete on disk: current and previous (§4.3).
5. **Cleanup failures are harmless.** Unremoved versions are unreferenced garbage, retried later (§4.3).
6. **Save cost scales with the change**, not the project size (§4.1).
7. **Startup checks only that referenced files exist.** There is no verify/repair command (§5, §7.2).
8. **Only `json_version: 3` projects open** (§7.1).

---

## 1. Directory layout

```
<project_folder>/
├── project.json                        # pointer to the current generation
├── session/                            # work state (§10); outside generations, optional
├── raw/
│   └── sources/
│       └── 0001/
│           └── xyz.npy                 # (N,3) float64, immutable, unversioned
├── revs/
│   ├── 000012-a3f1.json                # generation catalog, immutable
│   └── 000011-7b09.json                # previous generation
└── data/
    ├── sources/
    │   └── 0001/
    │       ├── 000009-4d81/assignment.npy   # (N,) int32
    │       └── 000012-a3f1/assignment.npy
    └── trees/
        └── 0007/
            └── 000005-2b7c/
                ├── xyz.npy             # (M,3) float64
                ├── source_id.npy       # (M,)  uint16
                └── local_id.npy        # (M,)  int32
```

Directory names are lowercase. Early v3 projects used `Sources` / `Trees`; if the lowercase
directory is missing and the capitalized one exists, it is used as is (`project_store._pool_dir`).

### 1.1 The three areas

| Area | Content | Mutability |
|---|---|---|
| `raw/` | Source coordinates, fixed at import | Write once, unversioned |
| `data/` | Mutable data, versioned per object | Versions are immutable; edits add new ones |
| `revs/` | Catalogs: which version each object uses | Immutable, one file per generation |

`project.json` is the only mutable file and the only fixed entry point (`session/` aside, §10).

### 1.2 Version directories

In `data/sources/<sid>/<rev>/` and `data/trees/<tid>/<rev>/`, `<rev>` is the generation that
**wrote** that version, not the current generation. With two generations kept, an object has at
most two versions. Sources and trees share the same `<id>/<rev>/` layout so path resolution and
GC use one code path.

### 1.3 Directory names

Source / tree IDs are zero-padded to 4 digits (more if > 9999) and parsed with `int(dirname)`.
Display names live only in the catalog.

### 1.4 File formats and dtypes

Uncompressed `.npy`.

| File | dtype | Notes |
|---|---|---|
| `raw/sources/<sid>/xyz.npy` | `float64` (N,3) | absolute coordinates |
| `data/sources/<sid>/<rev>/assignment.npy` | `int32` (N,) | `0` = unclassified, `n>0` = tree n; never negative |
| `data/trees/<tid>/<rev>/xyz.npy` | `float64` (M,3) | copy of `raw` (cache) |
| `data/trees/<tid>/<rev>/source_id.npy` | `uint16` (M,) | `0` is invalid |
| `data/trees/<tid>/<rev>/local_id.npy` | `int32` (M,) | index within the origin source |

---

## 2. rev ID

### 2.1 Format

`<6-digit sequence>-<4 random hex>`, e.g. `000012-a3f1`. The sequence is the parent's + 1, so
names sort by generation. Creation time is stored in the catalog (`created_at`), not the name.

### 2.2 Why the random suffix

An interrupted save leaves partial files under the new rev, and the next save reuses the same
sequence number. The random suffix guarantees a name is never reused, so leftovers stay
unreferenced and never mix with new data.

---

## 3. project.json and the catalog

### 3.1 project.json (pointer)

```json
{ "json_version": 3, "rev": "000012-a3f1", "prev_rev": "000011-7b09" }
```

| Key | Type | Meaning |
|---|---|---|
| `json_version` | int | schema version; only `3` is supported (§7.1) |
| `rev` | str | current generation |
| `prev_rev` | str \| null | previous generation; `null` for the first |

This is the only file ever replaced: temp file → fsync → `os.replace`.

### 3.2 Catalog (`revs/<rev>.json`)

```json
{
  "json_version": 3,
  "rev": "000012-a3f1",
  "parent": "000011-7b09",
  "created_at": "2026-09-07T14:30:12Z",
  "next_source_id": 3,
  "next_tree_id": 13,
  "sources": {
    "1": {
      "name": "tree_369460_8074920_01",
      "ref": "000012-a3f1",
      "n_points": 5234109,
      "n_assigned": 251043,
      "bbox": [[369460.1, 8074920.3, 12.0], [369560.9, 8075020.7, 41.2]]
    }
  },
  "trees": {
    "7": {
      "name": "tree007",
      "ref": "000005-2b7c",
      "n_points": 128555,
      "sources": { "1": 120345, "2": 8210 },
      "bbox": [[369465.0, 8074925.0, 12.5], [369520.0, 8074980.0, 38.0]]
    }
  }
}
```

| Key | Type | Meaning |
|---|---|---|
| `rev` | str | this catalog's rev ID (matches the file name) |
| `parent` | str \| null | previous generation; used to rebuild a lost pointer (§5.3) |
| `created_at` | str | UTC, RFC 3339 |
| `next_source_id` / `next_tree_id` | int | next ID to issue; monotonic, never reused |
| `sources[sid].name` | str | original LAS file name |
| `sources[sid].ref` | str | rev of `data/sources/<sid>/<ref>/assignment.npy` |
| `sources[sid].n_points` | int | rows in `raw/sources/<sid>/xyz.npy` |
| `sources[sid].n_assigned` | int | count of `assignment > 0` (cache) |
| `sources[sid].bbox` | [[x,y,z],[x,y,z]] | min / max |
| `sources[sid].origin_path` | str (optional) | absolute path of the imported file (every tile of a split file has the same one) |
| `sources[sid].imported_at` | str (optional) | import time, UTC, RFC 3339 |
| `trees[tid].name` | str | user-given tree name |
| `trees[tid].ref` | str | rev of `data/trees/<tid>/<ref>/` |
| `trees[tid].n_points` | int | point count |
| `trees[tid].sources` | {sid: count} | per-source point counts |
| `trees[tid].bbox` | [[x,y,z],[x,y,z]] | min / max |
| `trees[tid].created_at` | str (optional) | Create Tree time, UTC, RFC 3339 |
| `trees[tid].modified_at` | str (optional) | last save that rewrote the tree's points (including losing points to another tree) or renamed it |

- Object keys are strings (`"1"`), converted with `int()` on read.
- The optional keys are only for the Properties dialog. Catalogs written before they existed lack
  them; they read as `None` and are written only when set. `json_version` stays 3.
- Colors are not saved; they are reassigned from `PALETTE_COLORS` by ID order.
- View state (eye / lock / clip) is not in the catalog; it goes to `session/` (§10).

### 3.3 Path resolution

```python
raw_xyz(sid)    = raw/sources/{sid:04d}/xyz.npy
assignment(sid) = data/sources/{sid:04d}/{cat.sources[sid].ref}/assignment.npy
tree_dir(tid)   = data/trees/{tid:04d}/{cat.trees[tid].ref}/
```

All file access goes through the catalog via `raw_xyz_path` / `assignment_path` / `tree_dir`,
which are used only inside `core/project_store.py`.

### 3.4 Complete generations

Each catalog lists **every** source and tree; unchanged ones copy the previous `ref`. One
catalog fully describes its generation; no diff chain.

---

## 4. Saving

### 4.1 Procedure

`TreeStore.save` runs automatically after each Create Tree. It writes two kinds of change;
`has_unsaved_changes()` is `bool(pending or dirty_trees)`:

```python
pending:     dict[int, list[tuple[np.ndarray, int]]]  # source_id -> [(local_ids, new tree id), ...]
dirty_trees: set[int]                                 # trees to rewrite
```

If both are empty, no generation is created.

1. Read the current catalog and allocate a new rev `R` (§2.1).
2. For each dirty tree, write `data/trees/<tid>/R/{xyz,source_id,local_id}.npy` in full; fsync.
3. For each `sid` in `pending`: load the current `assignment`, scatter `a[local_ids] = tid`,
   write `data/sources/<sid>/R/assignment.npy`, fsync, recount `n_assigned`.
   This works without loading the source.
4. Build the new catalog: `rev = R`, `parent` = old rev, update `ref` / counts / bbox of the
   objects written above, copy all other entries. Write `revs/R.json` (temp → fsync → replace).
5. Replace `project.json` with `{rev: R, prev_rev: old}` ← **the single commit point**
   (`project_store.commit_catalog` does steps 4–5).
6. Clear `pending` and `dirty_trees`.
7. Garbage collection (§4.3); failures are ignored.

Unchanged objects cost nothing. A source in `pending` has its whole `assignment.npy` rewritten
(no delta files).

### 4.2 Write discipline

| Target | Method |
|---|---|
| `data/` and `raw/` npy | write directly to the final (new) path, then fsync |
| `revs/<rev>.json` | temp file → fsync → `os.replace` (no partial catalog may exist, §5.3) |
| `project.json` | temp file → fsync → `os.replace` (commit point) |

**Never overwrite an existing file**: no `np.save` to an existing path, no `mmap_mode="r+"`.
`mmap_mode="r"` is fine; release memmaps explicitly on Windows. Fsync order is data → catalog
→ pointer (directory fsync is best-effort on Windows).

### 4.3 Retention and garbage collection

Keep `rev` and `prev_rev`. `collect_garbage` runs after each save and after opening a project.

```
referenced = all sources[*].ref / trees[*].ref (and their ids) in the rev and prev_rev catalogs

delete:
  - revs/*.json other than rev / prev_rev
  - data/{sources,trees}/<id>/<v>/ whose <v> is not referenced
  - data/ id directories absent from both catalogs
  - raw/sources/<sid>/ absent from both catalogs with sid < next_source_id (deleted source, §4.6)

report only (never delete):
  - raw/sources/<sid>/ absent from both catalogs with sid >= next_source_id (interrupted import)
```

`raw/` is the only data that cannot be rebuilt without re-importing, so orphans are reported,
not deleted. GC failures are ignored and retried next time.

### 4.4 Rename

Only the catalog `name` changes, but catalogs are immutable, so a new generation is needed:
created immediately (catalog only) if there are no unsaved changes, otherwise folded into the
next save.

### 4.5 Deleting a tree (unassign)

The tree's points return to their sources as unclassified; the `trees[tid]` entry is removed.

- `(local_ids, 0)` is queued in `pending`; a 0-point tree commits a catalog-only generation at once.
- `next_tree_id` is not decremented; `tid` is never reused.
- The previous generation still references the tree, so it is recoverable for one generation.
- `TreeStore` stashes the removed entry so GC still counts it as referenced by the previous generation.

### 4.6 Deleting a source

Allowed only when `n_assigned == 0` and there are no unsaved changes (unload it first if loaded).
Commits a catalog-only generation without `sources[sid]` immediately.

- `next_source_id` is not decremented; a LAS with the same name can be re-imported under a new `sid`.
- Recoverable for one generation; afterwards `data/` is collected normally and `raw/` by the
  `sid < next_source_id` rule (§4.3).

---

## 5. Opening a project

### 5.1 Procedure

1. Read `project.json`. Missing/corrupt → §5.3. `json_version` not `3` → error (§7.1).
2. Read `revs/<rev>.json`.
3. Validate (§5.2).
4. On failure, offer "open previous generation / cancel"; retry steps 2–3 with `prev_rev`.
   Cancel if that also fails or `prev_rev` is `null`.
5. Garbage collection (§4.3).
6. Load no point data. Panels are filled from the catalog; the 3D view starts empty.

### 5.2 Validation

`check_refs` only checks that referenced files exist:

```
sources[*]: raw/sources/<sid>/xyz.npy, data/sources/<sid>/<ref>/assignment.npy
trees[*]:   data/trees/<tid>/<ref>/{xyz,source_id,local_id}.npy
```

Array contents are not read: with immutable files and a single commit point, interrupted writes
cannot cause inconsistency.

### 5.3 Lost project.json

It can be rebuilt: the catalog in `revs/` with the highest sequence is current, and its `parent`
is the previous one. The app asks before writing it (`MistApp._regenerate_pointer`). No backup copy
is kept.

---

## 6. Invariants

### 6.1 List

| # | Invariant |
|---|---|
| 1 | `len(raw xyz) == len(assignment) == sources[sid].n_points` |
| 2 | a tree's 3 files have the same length `M == trees[tid].n_points` |
| 3 | `sum(trees[tid].sources.values()) == trees[tid].n_points` |
| 4 | set of `np.unique(source_id)` == keys of `trees[tid].sources` |
| 5 | for each `(source_id[i], local_id[i])`: `assignment[local_id[i]] == tid` |
| 6 | `local_id[i] < sources[source_id[i]].n_points` |
| 7 | a point belongs to at most one tree (implied by `assignment`) |
| 8 | tree `xyz[i] == raw xyz[local_id[i]]` |
| 9 | `(assignment >= 0).all()` |
| 10 | `(source_id >= 1).all()` (`0` is a sentinel) |
| 11 | in memory, the source pool and tree pool share no points |
| 12 | every file referenced by the catalog exists |

Array order is not an invariant (trees are written grouped by `source_id`, but nothing relies on it).

### 6.2 What is checked

| # | Check |
|---|---|
| 12 | at startup (§5.2) |
| 1–6, 8–10 | not checked; maintained by the implementation |
| 7, 11 | hold by construction |

If inconsistency is suspected, reopen with `prev_rev` (§5.1 step 4, or edit `project.json`).

---

## 7. Legacy formats (v1 / v2)

### 7.1 Compatibility

No migration. If `json_version` is missing, `2`, or any value other than `3`, opening stops with
an explicit error (`UnsupportedProjectVersionError`) asking the user to recreate the project from
the LAS files. Never open partially.

### 7.2 Removed mechanisms

Removed in v3; **do not reintroduce**:

- Manifest-based multi-file commit (`.commit/manifest.json`, `CommitContext`, `recover_commit`,
  `_replace_with_retry`, ...).
- Verify / repair (`validate_*`, `repair_*`, the Verify / Repair buttons), replaced by §5.2 and
  §5.1 step 4.

---

## 8. Operations

### 8.1 Import

Import always finishes with the new sources **unloaded**; only Project panel rows are added.

The GUI first opens the Import dialog (`ui/import_dialog.py`): left = input files (LAS header only,
via `core.import_plan.read_point_summary`), right = the source name each becomes, editable, with the
catalog's existing sources listed above; an Import options panel (tile splitting) sits to the right and a
wide Import button below. Per-output problems (`core.import_plan.plan_outputs`: unreadable
header, too many tiles, empty name, a name containing `.`, step-0 collisions) are shown inline and
disable Import. The chosen names and grids go to `TreeStore.import_las_files(paths, names=..., grids=...)`.

**Source names.** New names are stored **without an extension** and may not contain `.`: the default
is the file stem with `.` replaced by `_` (`plot_1.2.las` → `plot_1_2`, `core.tree_store.default_source_name`),
and `import_las_files` rejects a name with `.` (`ValueError`). Projects made before this keep names such
as `a.las`; `core.tree_store.source_display_name` drops only a trailing `.las`/`.laz` (case-insensitive),
so both forms show as `a` in every panel/dialog, and `source_name_key` (its casefold) treats them as the
same name. Display and comparison of source names go only through these two functions, never
`Path(name).stem` (which would cut `plot.v2` to `plot`). Export writes `<display name>.las`.

**Input formats** (`core/point_reader.py`). `.las`/`.laz` are read with laspy; `.ply` with the
numpy-only reader `core/ply_io.py` (ascii / binary little- or big-endian; only `vertex` `x`/`y`/`z`,
other properties and elements skipped; a list property in `vertex` is rejected). Both are read as
`(n, 3)` float64 chunks, so the import steps below do not depend on the format. A PLY header has no
bounds, so the dialog scans all points once (`scan_bbox_xy`) when tile splitting needs the extent.

**Tile splitting** (`core/tiling.py`). With "Split into tiles" on, a file whose header XY extent is
wider than one tile gets a `TileGrid`: square tiles of the chosen size, origin at the header's XY
minimum. Tile `k = iy*nx + ix` (south-west first, west→east, then south→north). Each non-empty tile
becomes one source named `<name>_<k+1>`, zero-padded to the digits of `nx*ny`; empty tiles are
not created, so numbers can be skipped. Files that fit in one tile are imported whole under their own
name. Step 0 checks **every** tile name of the grid, including tiles that will turn out empty (the
dialog cannot know which without reading all points). `project_store.import_las_tiled_to_npy` reads
the LAS twice (no temp file, one chunk of memory): *Scanning* counts points per tile with
`bincount`; *Splitting* gives the non-empty tiles consecutive `sid`s in `k` order, allocates each
`xyz.npy` with `open_memmap`, and copies each chunk's points (stable-sorted by tile, so file order is
kept within a tile). The dialog caps a file at `MAX_TILES_PER_FILE` tiles.

0. Reject names that collide (trailing `.las`/`.laz` dropped, case-insensitive, `core.tree_store.source_name_key`)
   with existing sources or each other, before writing anything (`DuplicateSourceNameError`).
   This is a guard, not a catalog invariant (older projects may contain duplicates).
1. Allocate rev `R`.
2. Per LAS: issue `sid` from `next_source_id`; stream `chunk_iterator` into
   `raw/sources/<sid>/xyz.npy` via `open_memmap`; write a zero `data/sources/<sid>/R/assignment.npy`; fsync.
   A tiled LAS does the same per non-empty tile, with consecutive `sid`s.
3. Write `revs/R.json` with the new entries.
4. Replace `project.json` ← commit point.
5. Garbage collection.

A multi-file import is one generation. If interrupted, the next attempt reissues the same `sid`;
since overwriting is forbidden, import first deletes an existing `raw/sources/<sid>/` **only if
that `sid` is not in the current catalog**.

### 8.2 Export

Pure file operation, independent of what is loaded:

- tree: read `tree_dir(tid)/xyz.npy`
- unclassified points of a source: `assignment_path(sid) == 0`, gathered from `raw_xyz_path(sid)` via mmap

### 8.3 Load / unload

Paths go through the catalog (§3.3). `load_source` applies `pending` to `assignment` before taking
`== 0`, otherwise moved points reappear (invariant 11). Dirty trees cannot be unloaded.

---

## 9. Out of scope

Deliberately not implemented; each can be added without changing the data structures.

| Item | Status |
|---|---|
| Rollback UI | no (§5.1 step 4 dialog / edit `project.json`) |
| Verify command (invariants 4–10) | future |
| Rebuild command (assignment / tree xyz) | future |
| More than 2 generations | no (would only need more catalogs kept) |
| Per-tree rollback | no (would be one `ref` change) |
| Auto-delete empty trees | no; 0-point trees stay listed |
| float32 coordinates | deferred |
| Multi-instance locking | no; last writer wins, but nothing is corrupted |
| Export file name collisions | not handled |

---

## 10. Work state (session/)

Created trees are auto-saved, but in-memory work state is not: loaded pools, Hide results,
eye / lock, height clip, selection, camera. `session/` stores it so work can be resumed after a crash.

### 10.1 Role

- Disposable and **outside the generational store**: `TreeStore.open`, `check_refs` and GC never
  read it. If it is broken it is ignored; the project always opens.
- Exempt from "never rewrite files": `session/session.json` is replaced each time.
- Not stored: colors, undo history (`clip_history`), `pending` / `dirty_trees`.

### 10.2 Files

```
session/
├── session.json          # temp → fsync → os.replace
└── masks-<token>.npz     # Hide / selection bit masks; new name each time
```

Write order: masks → `session.json`, then delete unreferenced masks (failures ignored).

| Built by | Adds |
|---|---|
| `TreeStore.export_view_snapshot` | `rev`, `sources`, `trees`, `height_range`, mask arrays |
| `MistApp._write_session_snapshot` | `clean_exit`, `saved_at`, `camera` (`PointCloudScene.camera_state`) |
| `project_store.write_session` | `format`, `masks_file`; writes npz + JSON |

### 10.3 session.json

```json
{
  "rev": "000012-a3f1",
  "sources": [
    { "id": 1, "visible": true,  "locked": false },
    { "id": 2, "visible": false, "locked": false }
  ],
  "trees": [
    { "id": 7, "ref": "000005-2b7c", "visible": true, "locked": true }
  ],
  "height_range": [12.5, 18.0],
  "clean_exit": false,
  "saved_at": "2026-11-30T04:12:09Z",
  "camera": { "center": [369490.2, 8074950.8, 25.1], "distance": 63.4,
              "azimuth": 45.0, "elevation": 30.0 },
  "format": 1,
  "masks_file": "masks-9f2c4e01a7b3d856.npz"
}
```

| Key | Type | Meaning |
|---|---|---|
| `format` | int | must be `1`, otherwise the file is ignored |
| `rev` | str | generation when written; informational only |
| `clean_exit` | bool | `true` only on a normal close (§10.5) |
| `saved_at` | str | UTC, shown in the resume dialog |
| `masks_file` | str | npz in the same folder; must start with `masks-` |
| `sources[]` | list | loaded sources in load order: `id`, `visible`, `locked` |
| `trees[]` | list | loaded trees in load order: `id`, `ref`, `visible`, `locked` |
| `height_range` | [z_min, z_max] \| null | committed height clip (Edit previews are not written) |
| `camera` | object | `center` (world coords), `distance`, `azimuth`, `elevation` (degrees) |

`sources` / `trees` are arrays (to keep load order) and contain only loaded objects present in the
catalog. Resume loads all sources, then all trees.

### 10.4 `masks-<token>.npz`

Written with `np.savez`, read with `allow_pickle=False`. Each mask is two members:

| Member | dtype / shape | Content |
|---|---|---|
| `<key>` | uint8 (ceil(n/8),) | `np.packbits` of the bool mask |
| `<key>__len` | int64 () | original length n |

`<key>` is `<tag>_<kind>_<id>` (`TreeStore._snap_key`): `tag` = `hide` (True = hidden) or `sel`
(True = selected); `kind` = `src` / `tree`; `id` in decimal. Example: `hide_src_1`, `sel_tree_7`.
All-False masks are omitted; an unreadable npz means "no masks".

Masks are stored in stable coordinates, never pool rows:

| Pool | Mask length | Bit i means | Discarded when |
|---|---|---|---|
| source | `sources[sid].n_points` | point with `local_id == i` | length differs |
| tree | tree row count | row i of `data/trees/<tid>/<ref>/` | `ref` or length differs |

`restore_view_state` maps source masks back to pool rows via `mask[pool.local_id]`. A discarded
tree mask loads that tree fully visible and unselected.

### 10.5 When it is written

- `_schedule_session_save` (2 s debounce) is called from `MistApp._redraw`, lock changes and
  camera interaction end.
- While open it writes `clean_exit: false`; Close / Open / New Project / window close write
  `true`. Finding `false` on open means the previous run crashed.
- Writing is suspended (`_session_hold`) until the resume question is answered and while resuming.

### 10.6 Resume

If `session/` lists at least one loaded pool, the app asks whether to resume (wording differs after
a crash). Resume calls the normal `TreeStore.load_*`, then `TreeStore.restore_view_state`, then
restores selection and camera. Missing objects and mismatched masks are dropped and counted in the
status bar. Declining leaves `session/` in place.
