# 3. Workflow

> [!NOTE]
> This manual is written for **MIST v0.2.0**. Some screens and button names differ in the
> current release (v0.2.1). To follow the manual exactly, install
> [v0.2.0](https://github.com/junpei-kariyazono/mist/releases/tag/v0.2.0).

This chapter walks through the whole job, from an empty project to exported trees. The first
time, follow the steps in order. With one LAS or LAZ file that contains at least one tree, your
first tree takes about five minutes. After that, use the steps as a reference.

<!-- TODO(author): link the sample LAS on Zenodo (DOI) once it is published. -->

1. [Set up a project](#step-1-set-up-a-project)
2. [Import point clouds](#step-2-import-point-clouds)
3. [Load what you need](#step-3-load-what-you-need)
4. [Keep only the clouds you need](#step-4-keep-only-the-clouds-you-need)
5. [Select and isolate one tree](#step-5-select-and-isolate-one-tree)
6. [Create the tree](#step-6-create-the-tree), then repeat Steps 3–6 for the next tree
7. [Export LAS files](#step-7-export-las-files)

For what each button does, see [The Main Window](02-interface.md).

### Workflow at a glance

![Sources load from the project into the session. Create Tree saves the selection back to the project as tree_001. Export reads the saved trees.](images/workflow-session.png)

Each filled dot is a selected point. Here, Sources 1, 3, and 5 contribute points to the
same tree. Source 6 is loaded for context. Click **Create Tree** and name the tree
`tree_001`. MIST saves it in the project with each point’s coordinates and original source and point IDs.

Use **Unload All** and load the sources for the next tree. When you are ready to export,
choose the saved trees in **Export**. MIST reads their coordinates from the project
and writes one LAS file per tree, even if the session is empty.

---

## Step 1. Set up a project

1. Start MIST and click **New Project** in the left panel.
2. In **Project name**, enter a name for your project folder, for example `mist_tky`.
3. Next to **Location**, click **Browse...** and choose the parent folder, for example
   `C:\Users\kariyazono`.
4. Check the path shown under **Will create**. In this example, it is
   `C:\Users\kariyazono\mist_tky`. Click **OK** to create and open the project.

![The New Project dialog with the project name, parent folder, and resulting path](images/new-project.png)

*The screenshot uses `mist_test` as the project name.*

If a folder with that name already exists and is not empty, MIST asks before turning it into
a project. Existing files in it are left alone.

> **Keep your project folders outside the MIST installation folder.** Store them in
> Documents, on a data drive, or anywhere else you back up.

### Opening a project

1. Click **Open Project**.
2. Browse to the parent folder and select the project folder that contains `project.json`.
   In the example below, open `C:\Users\kariyazono` and select `mist_test`.
3. Click **Select Folder** to open the project.

<img src="images/open-project.png" alt="Select a project folder dialog with mist_test selected" width="760">

If you select a folder that is not a MIST project, MIST tells you so and does nothing.

### Closing a project

Click **Close Project**. Your trees are already saved automatically.

To switch to another project, close the current one first. **New Project** and
**Open Project** are unavailable while a project is open.

### Resuming previous work

While a project is open, MIST also keeps your **work state** in the project folder: the
sources and trees you have loaded, the points you have hidden, eye and lock settings, the
applied height clip, the selection, and the camera. It is written about two seconds after you
stop working, so it survives even if MIST closes unexpectedly.

When you open a project that had something loaded, MIST asks **Resume previous work**. If MIST
did not exit normally last time, the dialog says so.

![Resume previous work dialog showing 12 sources and 0 trees in the saved session, with Yes and No buttons](images/resume-previous-work.png)

- **Yes** loads the same sources and trees again and restores everything listed above.
- **No** opens the project with nothing loaded.

Colors and the **Undo** (Ctrl+Z) history are not restored. If a source or tree changed or was
removed since the work state was written, it is skipped, and the status line says how many
items could not be restored.

---

## Step 2. Import point clouds

1. Click **Import**. The **Import Point Clouds** window opens.
2. Click **Add files...** and select the `.las`, `.laz`, or `.ply` files you want to import. If the
   folder contains only the files for this project, click in the file list and press
   **Ctrl+A** to select them all, then click **Open**.

   <img src="images/select-las-files.png" alt="Multiple LAS files selected together in the file picker" width="760">

3. Check the list. Each row pairs a file you selected (left: file name, points, size) with the
   source it will become in the project (right: **Name in project** and **Status**). Sources
   already in the project are listed in gray at the top.
   - **Name in project** is the name shown in the Project panel, without an extension. It starts as
     the file name without its extension (any `.` in it becomes `_`, e.g. `plot_1.2.las` →
     `plot_1_2`). To change it, double-click the cell. Names cannot contain `.`.
   - To drop a file from the list, select its row and click **Remove**. Click **Add files...**
     again to add more.
   - When you add many files at once, a progress window shows while MIST reads each file's
     header. **Cancel** stops there and keeps the files read so far in the list.
4. To split wide point clouds into tiles, turn on **Split into tiles** in the **Import
   options** panel on the right and set the **Tile size** (default 20 m). Each file wider than
   one tile is shown with one row per tile below it, named `name_01`, `name_02`, … (numbered
   from the south-west corner, west to east, then south to north). Files that fit in one tile,
   such as a single tree, are imported whole and keep their name. Tiles that contain no points
   are not created, so some numbers may be missing after import.
5. When every row shows **Ready** (or **Split into up to N tiles**), click the **Import** button
   at the bottom.

A progress window shows each file as it is read. When it finishes, each file appears as a
source under **Source** in the **Project** list on the right. Nothing is drawn in the 3D view
yet. Imported files are **not loaded** automatically.

Things to know:

- **Import all LAS/LAZ files for the project**, including one file per segmented tree and
  any files containing unassigned points. A branch missing from one tree may be in a
  neighboring tree's file or among the unassigned points. You can then load just the
  sources you need for each correction.
- **Split point clouds that cover a wide area into tiles.** For example, if unassigned
  points span the whole plot, turn on **Split into tiles** (e.g., 20 m × 20 m) so you can load
  just the tiles near the tree. Splitting reads the file twice, so it takes longer than a
  plain import. For a PLY file, MIST also reads all points once when you turn splitting on,
  because a PLY header does not record the extent.
- **Only the X, Y, Z coordinates are imported.** Intensity, classification, color, GPS time,
  normals, faces, and other attributes are not kept.
- **PLY files** can be ASCII or binary (little- or big-endian). Coordinates stored as `float`
  (32-bit) keep only about 7 significant digits, so large map coordinates (such as UTM) lose
  millimetre detail; export PLY with `double` coordinates when you can.
- **Source names must be unique.** A row whose name matches a source already in the project —
  or another row — is shown in red with the reason, and **Import** stays disabled until you
  rename it in the **Name in project** column (or remove it). Names are compared without the
  extension and ignoring case, so `a.las`, `A.LAZ`, and `a` count as the same name. A file whose
  header cannot be read is also shown in red.
- The original LAS/LAZ/PLY files are not changed or moved. MIST copies the coordinates into the
  project folder.

---

## Step 3. Load what you need

A branch that belongs to your target tree may be in a neighboring source file. Use
**Load Neighbors** to bring the target and nearby clouds into the same 3D view.

1. In the **Project** list, right-click the source or tree you want to work on and choose
   **Load Neighbors**. This example starts from source `3033`.

   ![Context menu for source 3033 in the Project list showing Load Neighbors](images/load-neighbors-menu.png)

2. The dialog opens with the results for the current **Search distance** (1.00 m by
   default) already listed. To use another distance, change it and click **Search** to
   recalculate.

3. Review the results under **Source** and **Tree**, leave the items you want checked,
   and click **Apply**. The example includes the origin and 28 neighboring sources.

   ![Search results with 29 sources checked and the Apply button below the list](images/load-neighbors.png)

4. Check the **Loaded** list and the 3D view. All 29 sources are now visible in this example.

   ![The 3D view showing the colored point clouds and the Loaded list showing 29 sources](images/load-neighbors-loaded.png)

---

## Step 4. Keep only the clouds you need

Loading neighbors often brings in more than the tree you are about to work on needs. Fewer
clouds on screen means fewer points in the way of your polygons. Use the tools below to see
which loaded sources and trees actually touch your target, then unload the rest.

### Checking which tree a point belongs to

1. Click **Identify Point**.
2. Click a point in the 3D view.

![Orange outlines mark the Identify Point button, the floating label “source / 3036.las” in the 3D view, and the matching 3036 cell in the Loaded list.](images/identify-point.png)

The status line shows `source / <name>` or `tree / <name>`, and that source or tree is
highlighted. Press **Esc** to clear the highlight.

You can also click a row in the **Loaded** list to highlight it in the 3D view, or click its
eye to hide it for a moment and see what is behind it.

### Measuring distance between clouds (C2C)

With at least two clouds loaded, use C2C to estimate the shortest 3D distance from each
cloud to your target. Use the distances to decide which clouds to inspect first.

1. Click the **table icon** at the right of the **Loaded** header to open **Advance (Loaded)**.

   <img src="images/c2c-advance.png" alt="Right side of the 3D view with Project above Loaded. The table icon in the Loaded header is outlined in orange." width="680">

2. Under **C2C target**, choose the cloud you are working on (here, `Source / 3036`).
   Click **Compute**. The **C2C (m)** column marks that cloud as **Target** and shows
   the distance in meters for each other cloud. Click **Close** to return to the 3D view.

   ![Target set to Source / 3036, with Compute and the C2C results column outlined](images/c2c-compute.png)

3. In the **Loaded** header, click the **up/down arrows** next to the table icon and
   choose **C2C** to display the distances in the list.

   <img src="images/c2c-metric.png" alt="The Loaded header beside the 3D view, with its up/down arrows and the C2C menu option outlined." width="680">

4. Click the **C2C** column header to sort by distance. With the arrow pointing up,
   the nearest clouds appear first and the farthest are at the bottom.

   <img src="images/c2c-sort.png" alt="The Loaded list below Project, with the C2C column header outlined and distances increasing below the target." width="680">

5. Start at the bottom of the sorted list. In this example, `2342` is farthest from
   the target at **5.481 m**. Click its name to highlight the cloud in the 3D view.
   If it contains no points you need for this tree, click its **eye icon** to hide it.
   Work upward, checking each cloud before hiding it.

   ![Source 2342 and its eye icon outlined at the bottom of the Loaded list. An arrow points up from that row to show the review order.](images/c2c-review.png)

For large clouds, MIST samples about 10% of the points, so the reported distance can
exceed the true minimum. Hidden clouds stay loaded. Loading or unloading a cloud clears
the C2C results.

### Unloading what you don't need

Right-click each cloud you do not need → **Unload**, or use **Unload** in the **Actions**
column of **Advance (Loaded)**. If you only want it out of sight for now, turn off its eye
instead.

---

## Step 5. Select and isolate one tree

### 1. Hide unwanted points with a polygon

**Draw the polygon.** Rotate the view until you can distinguish the target tree from its neighbors. Click **Start** (Space), then left-click to place at least three corners around the points you want to hide. In the example, the yellow outline encloses part of the neighboring tree on the right and the ground around the target. Right-click to finish, or press **Esc** to cancel.

![Start outlined in orange while a yellow polygon is drawn around neighboring points](images/polygon-draw.png)

**Check the selection, then click Hide.** Selected points turn red. The polygon reaches through the scene, so rotate the view to check whether it also picked up any branches of the target tree. If it did, press **D** to deselect and draw again. When the red points are the ones you want to remove from view, click **Hide** (H).

![Selected points in red, with the Hide button outlined in orange](images/polygon-selected.png)

**Inspect what remains.** The selected ground points and the lower part of the neighboring tree have disappeared. Part of its yellow crown is still visible at the upper right. Rotate the view and repeat the polygon selection and **Hide** wherever unwanted points remain. To inspect one height range at a time, click **Edit** under **Height Clip** (outlined below).

![After Hide, the neighboring trunk and selected ground points are hidden while part of the yellow crown remains](images/polygon-hidden.png)

**Undo** (Ctrl+Z) restores the last group you hid. **Reset** (R) in the **Selection** section restores all hidden points. Hiding points leaves the source data intact.

<a id="limiting-the-view-to-a-height-range"></a>

### 2. Isolate the tree one height range at a time

1. **Edit the first height range.** Click **Edit** under **Height Clip**. Start near the base, where you can identify the target trunk. Drag the two handles on the bottom slider until the trunk section lies between the blue and brown planes. Click **Apply**.

   ![Height clip editor showing the lower trunk layer between two planes, with Apply outlined](images/height-clip-edit.png)

2. **Check the active slice.** The left panel now shows **Active** and the height limits (−13.75 to −3.22 m in this example). Rotate the slice until you can distinguish the target trunk from its neighbors. Click **Start** to draw a polygon around unwanted points.

   ![Active lower slice showing several trunks and the ground, with Start outlined](images/height-clip-active.png)

3. **Hide the selected points.** Right-click to finish the polygon. Check that the neighboring stems and ground you enclosed are red and that the target trunk is outside the selection. Click **Hide**.

   ![Neighboring stems and ground selected in red beside the white target trunk, with Hide outlined](images/height-clip-selected.png)

4. **Isolate the target trunk in this slice.** Rotate the view and repeat **Start** and **Hide** until the target trunk stands on its own. Click **Edit** under **Height Clip** to move to the next layer.

   ![The isolated trunk in the lower slice, with Height Clip Edit outlined](images/height-clip-trunk.png)

5. **Move up to the branches.** Shift the height range upward, keeping a little overlap with the previous slice so you can follow the trunk into the branches. The next range shown here is −4.03 to 3.76 m. Click **Apply**, then repeat the polygon and hide operations in this slice. Continue upward through the crown.

   ![The next height range previewed across the lower branches, with Apply outlined](images/height-clip-next.png)

6. **Review the whole tree.** Click **Reset** under **Height Clip** to show all heights together. The points hidden with **Hide** stay hidden. Rotate the tree to check the trunk and crown, then click **Start** and enclose the whole tree for Step 6.

   ![The isolated tree from trunk base to crown with Height Clip inactive](images/height-clip-result.png)

Changing the height range preserves your selection. **Invert** (I) also acts outside the current range. If selected points lie outside the clip, **Hide** or **Create Tree** prompts you to **Reset Height Clip**. Review the full selection before continuing.

---

## Step 6. Create the tree

1. **Select the whole tree.** Click **Start** and draw a polygon around the isolated tree, from the trunk base to the outermost branches. Right-click to finish. Check that the whole tree is highlighted in red.

   ![A yellow selection polygon encloses the trunk and crown](images/create-tree-select.png)

2. **Create and name the tree.** Click **Create Tree**. In the dialog, keep the suggested name or enter your own (here, `final_3036`), then click **OK**.

   ![The selected tree in red and the Create Tree dialog with final_3036 entered](images/create-tree-name.png)

3. **Confirm the new entry under Loaded → Tree.** Look for the name you entered. In this example, the new row reads **final_3036**, and its brown color swatch matches the tree in the 3D view. MIST saves the tree to the project automatically.

   ![The Tree group and its new final_3036 row outlined in orange in the Loaded panel](images/create-tree-added.png)

If the selection includes points that already belong to another tree, those points move to
the new tree, and the other tree is saved without them. This is how you split a tree or move
branches from one tree to another.

### Moving on to the next tree

1. Click **Unload All** at the bottom of the **Loaded** list to clear the view. The new tree
   is already saved, so nothing is lost.
2. Repeat [Steps 3–6](#step-3-load-what-you-need) for the next tree, until the source's
   **Prog.** in the **Project** list reaches *Done*.

---

## Step 7. Export LAS files

1. **Open the export dialog.** Click **Export** in the left panel. You can export a saved tree even after **Unload All**.

   ![The Export button outlined in orange with the Loaded list empty](images/export-open.png)

2. **Select the tree.** Under **Tree**, check `final_3036`, the tree created in Step 6. Leave **Source** unchecked to export just this tree, then click **OK**. To export a whole group, check its header.

   ![The checked final_3036 row and the OK button in Select Clouds to Export](images/export-select-tree.png)

3. **Choose the output folder.** Select a destination (here, `export_data`) and confirm with **Select Folder**.

   ![The folder field showing export_data and the button to confirm the destination](images/export-destination.png)

The example above exports `trees/final_3036.las`. If you also check `3036` under **Source**, MIST saves the remaining unassigned points from that source to `sources/3036.las`.

```text
export_data/
├── trees/
│   └── final_3036.las   # All points assigned to this tree
└── sources/
    └── 3036.las         # Remaining unassigned points (if this source is checked)
```

You do not need to load anything before exporting; MIST reads directly from the project.
Trees or sources with no points are skipped.

About the exported files:

- LAS 1.2, point format 3
- **X, Y, Z only.** No intensity, classification, color, or other attributes.
- Coordinates are stored with 1 mm precision.
- **No coordinate reference system (CRS) is written.** Assign it in your GIS software if
  needed.
