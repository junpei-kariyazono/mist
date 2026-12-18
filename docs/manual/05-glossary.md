# 5. Glossary

**Advance** — A table of all sources and trees with point counts, progress, size, and
position. Opened from the table button in the right panel.

**Assigned / unassigned** — A point is *assigned* when it belongs to a tree. All other points
are *unassigned* and belong to their source.

**C2C (cloud-to-cloud distance)** — The shortest distance between two point clouds. Measured
in **Advance (Loaded)**.

**Clip** — Hiding points from view. MIST has two kinds: **Hide** (points you selected) and the
**Height Clip** (points outside a height range). Neither deletes points or changes your
trees. Both are kept in the work state and come back when you resume.

**Eye** — The toggle that shows or hides a whole source or tree.

**Height Clip** — A height range. Only points between the minimum and maximum height are
shown.

**Load / unload** — Reading a source or tree into memory and drawing it, or removing it from
memory. Only loaded points can be seen and selected.

**Lock** — The toggle that protects a source or tree from selection.

**Neighbors** — Sources and trees whose bounding boxes are within a given distance of the one
you are working on.

**Polygon selection** — Selecting points by drawing a shape on the screen. Every visible point
inside the shape is selected, at any depth.

**Prog. (progress)** — The share of a source's points that are still unassigned. *Done* means
0%: every point belongs to a tree.

**Project** — A folder that holds your imported sources, your trees, and their history.

**Revision** — One saved state of the project. MIST keeps the current and the previous one.

**Source** — One imported LAS/LAZ or PLY file (or one tile of it) inside the project.

**Tree** — A set of points saved with **Create Tree**, representing one individual tree.

**Work state / resume** — What you were in the middle of: loaded sources and trees, hidden
points, eye and lock, the height clip, the selection, and the camera. MIST keeps it while a
project is open and offers to resume it the next time you open the project. Colors and the
Undo history are not kept.
