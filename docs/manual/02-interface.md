# 2. The Main Window

The window has three parts: the **left panel** with tools, the **3D view** in the center,
and the **right panel** with your sources and trees.

![The main window: left panel, 3D view, and right panel](images/interface-overview.png)

## Left panel

The left panel is arranged from top to bottom in the order you usually use it.

### Project

| Button | What it does |
|---|---|
| **New Project** | Creates a new project folder and opens it |
| **Open Project** | Opens an existing project folder |
| **Close Project** | Closes the current project |

**New Project** and **Open Project** are unavailable while a project is open. Close the
current project first.

### LAS

| Button | What it does |
|---|---|
| **Import** | Adds LAS/LAZ or PLY files to the project as sources |
| **Export** | Writes trees and unassigned points to LAS files |

### View

The first two rows are view presets. Hover over a button to see its name.

| Button | Looks at the data from |
|---|---|
| **Top** | Above (looking down −Z) |
| **Bottom** | Below (looking up +Z) |
| **Front** | −Y side, looking toward +Y |
| **Back** | +Y side, looking toward −Y |
| **Left** | +X side, looking toward −X |
| **Right** | −X side, looking toward +X |
| **Iso** | An angled (isometric) view |
| **Fit** | Zooms so that all visible points fit in the view |

Presets change only the viewing direction, not the zoom.

| Button | What it does |
|---|---|
| **Set Center** | Click a point to make it the center of rotation |
| **Identify Point** | Click a point to see which source or tree it belongs to |

### Selection

| Button | Key | What it does |
|---|---|---|
| **Start** | Space | Starts drawing a selection polygon |
| **Deselect** | D | Clears the selection |
| **Hide** | H | Hides the selected points |
| **Invert** | I | Selects everything that is not selected, and deselects the rest |
| **Undo** | Ctrl+Z | Brings back the points from the last **Hide** |
| **Reset** | R | Brings back all hidden points |
| **Create Tree** | — | Saves the selected points as a new tree |

### Height Clip

Shows whether a height limit is applied (**Active** / **Inactive**) and the current **MIN** and
**MAX** heights.

| Button | What it does |
|---|---|
| **Edit** | Opens the height bar over the 3D view so you can set the range |
| **Reset** | Removes the height limit |

See [Limiting the view to a height range](03-workflow.md#limiting-the-view-to-a-height-range).

### Status line

The bottom of the left panel shows the result of the last action, for example
`Selected: 12,345 pts — press Hide to hide them`.

## 3D view

| To | Do this |
|---|---|
| Rotate | Drag with the left mouse button |
| Pan | Drag with the right mouse button |
| Zoom | Scroll the mouse wheel |

The axis indicator in the bottom-right corner shows which way X, Y, and Z point.

While you rotate or zoom, MIST draws fewer points so the view stays smooth. The full detail
comes back as soon as you stop.

## Right panel

The right panel has two lists. Drag the line between them to change how much space each
list gets. Neither list can be made smaller than a few rows.

### Project list

Shows **every** source and tree in the project, whether loaded or not.

- Right-click a row for **Load** / **Unload**, **Load Neighbors**, and more
  (see the table below).
- The column on the right shows a value for each row. Click the ⇅ button in the header to
  switch between:
  - **Prog.** — the share of the source's points that are still unassigned. *Done* means every
    point has been assigned to a tree.
  - **Points** — the total number of points
  - **Unassigned** — the number of unassigned points
- The table button opens **Advance**, a searchable table of all sources and trees.

### Loaded list

Shows only what is currently loaded and drawn in the 3D view. Each row has three toggles:

| Column | Click to |
|---|---|
| Lock | Lock or unlock. Locked points cannot be selected. |
| Eye | Show or hide the whole source or tree |
| Color swatch | Pick a different display color |

Clicking a row highlights that source or tree in the 3D view.

The header has the same ⇅ value button (**Prog.**, **Points**, and **C2C** after a distance
calculation) and a table button for **Advance (Loaded)**. **Unload All** at the bottom unloads
everything.

### Right-click menu

| Item | Sources | Trees | What it does |
|---|---|---|---|
| **Load** / **Unload** | ✓ | ✓ | Draws the points in the 3D view, or removes them from memory |
| **Load Neighbors** | ✓ | ✓ | Finds and loads nearby sources and trees |
| **Rename** | | ✓ | Renames the tree |
| **Return to Unassigned** | | ✓ | Deletes the tree and gives its points back to their sources |
| **Delete Source** | ✓ | | Removes the source from the project |
| **Properties...** | ✓ | ✓ | Shows the details of one row: for a source, the original file path and import time; for a tree, when it was created and last modified, and which sources its points come from |

Sources and trees made before this was added show **—** for the original file and the times.
