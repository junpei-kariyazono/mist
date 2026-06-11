# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MIST (Manual Individual tree Segmentation Tool) — a PyQt5 + Vispy desktop app for manually
segmenting individual trees out of LiDAR point clouds (LAS/LAZ files).

## Running

```
python main.py [optional_folder_path]
```

If a folder path is passed, it is loaded automatically on startup (calls `_load_folder` after
the window is shown). Otherwise use the "LASフォルダを開く" button to pick a folder containing
`.las`/`.laz` files.

Dependencies (no requirements.txt present — installed in `.venv`): `PyQt5`, `vispy`, `numpy`,
`laspy`. There is no test suite, lint config, or build step in this repo.

## Architecture

```
main.py     - MistApp (QMainWindow): wires UI signals to TreeStore operations, owns the
              point-in-polygon selection logic and orchestrates scene refreshes.
core/
  las_io.py     - load_las / load_folder: reads .las/.laz into (xyz ndarray, attrs dict)
  tree_store.py - TreeStore: holds point cloud data and visibility/clip state
ui/
  panel.py - SidePanel: left sidebar (open folder, source checkboxes, polygon/clip buttons),
             communicates upward only via pyqtSignal
  scene.py - PointCloudScene: Vispy SceneCanvas wrapper, polygon-selection mouse handling,
             world-to-screen projection
```

### Data model (see README.md for the canonical reference)

- `TreeStore.sources: dict[str, np.ndarray]` — per-LAS-file `(N,3)` xyz arrays, the immutable
  "raw material". Keyed by filename (e.g. `"a.las"`).
- `TreeStore.view_state["visible_indices"]: dict[str, np.ndarray]` — indices into `sources[name]`
  that are currently visible/displayed.
- `TreeStore.view_state["clip_history"]: deque(maxlen=20)` — snapshots of `visible_indices` for
  Undo, pushed by `clip_by_indices` / `clip_by_indices_exclude`.
- `trees: dict[str, dict[str, np.ndarray]]` (per README, planned/manual) — individual tree
  segments as named groups of indices per source file. Not yet implemented in `tree_store.py`.

### Selection flow (polygon clip)

This is the core interaction and spans all three layers — read all of them together when
touching selection logic:

1. `SidePanel` emits `sig_polygon_select` → `MistApp._on_start_polygon` →
   `PointCloudScene.start_polygon_selection()` (disables camera interaction, enters polygon mode).
2. `PointCloudScene` collects screen-space vertices on left-click, draws a yellow guide line,
   and on right-click (≥3 points) calls `on_polygon_selected(screen_pts)`.
3. `MistApp._on_polygon_selected`:
   - For each visible source, projects its currently-visible world xyz to screen space via
     `PointCloudScene.world_to_screen` (uses Vispy's actual `node_transform`, not a hand-rolled
     MVP matrix — this was a deliberate fix for selection drift caused by camera angle/FOV math).
   - Runs `_points_in_polygon` (ray casting) in screen space to determine which points are inside.
   - Re-renders: non-selected points white (`SOURCE_COLOR`), selected points red
     (`SELECTED_COLOR`), as separate Vispy `Markers` layers (`src:<name>` / `sel:<name>`).
4. "選択範囲を非表示" → `TreeStore.clip_by_indices_exclude` removes selected indices from
   `visible_indices` (snapshotting prior state for Undo) → `_refresh_scene()`.
5. Undo/Reset map to `TreeStore.undo_clip()` / `TreeStore.reset_clip()`.

### Scene layer convention

Vispy `Markers` layers are tracked in `PointCloudScene._markers` by string id:
- `src:<filename>` — visible (non-selected) points for a source
- `sel:<filename>` — selected (red) points for a source

`clear_all_layers()` / `set_layer()` / `set_layer_visible()` are the only ways layers should be
manipulated; don't reach into `_markers` directly from `main.py`.

### Camera

`ui/scene.py` defines `_PanRightCamera(scene.cameras.TurntableCamera)` which remaps right-drag
to panning (computed manually from azimuth/elevation) while left-drag remains the default
turntable rotation. Left-click/right-click are also overloaded for polygon-selection vertex
add/confirm when in polygon mode — `view.camera.interactive` is toggled to avoid conflicts.
