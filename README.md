<p align="center">
  <img src="fig/icon.png" alt="MIST logo" width="144">
</p>

<h1 align="center">MIST</h1>

<p align="center">
  Manual Individual tree Segmentation Tool
</p>

<p align="center">
  <a href="https://github.com/junpei-kariyazono/mist/releases/latest">
    <img src="https://img.shields.io/github/v/release/junpei-kariyazono/mist" alt="Release">
  </a>
  <a href="https://doi.org/10.5281/zenodo.24825386">
    <img src="https://zenodo.org/badge/DOI/10.5281/zenodo.24825386.svg" alt="DOI">
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/github/license/junpei-kariyazono/mist" alt="License">
  </a>
  <img src="https://img.shields.io/badge/platform-Windows-0078D7?logo=windows" alt="Windows">
  <a href="https://youtu.be/KYfKILkBxAU">
    <img src="https://img.shields.io/badge/tutorial-YouTube-red?logo=youtube" alt="Tutorial">
  </a>
</p>

<p align="center">
  <strong>A 3D tool dedicated to manual correction of individual-tree segmentation results.</strong><br>
  Lightweight and intuitive, it provides the essential tools for the task.
</p>

<p align="center">
  <a href="https://github.com/junpei-kariyazono/mist/releases">📦 Download</a> ·
  <a href="https://youtu.be/KYfKILkBxAU">▶️ Video</a> ·
  <a href="docs/manual/03-workflow.md">🚀 Workflow</a> ·
  <a href="docs/manual.md">📚 User Manual</a> ·
  <a href="https://github.com/junpei-kariyazono/mist/issues">💬 Get help</a>
</p>

![MIST interface showing point-cloud inspection, polygon selection, and tree isolation in 3D](fig/mist_overview.png)

## 🌲 Key features

- ☁️ **On-demand loading:** Work with large LiDAR datasets by loading only the clouds you need.
- 🧊 **3D inspection:** Check tree boundaries and overlaps with neighboring trees from
  different viewpoints to find segmentation errors.
- ✂️ **Manual correction:** Select and reassign points with polygons. Hide obstructing
  points and limit the visible height range to isolate the tree you are correcting.

## 📦 Download and install

Requires **Windows 10 / 11 (64-bit)** and **OpenGL 2.1 or later**.
No complicated setup required—just download and run the installer.

Download `MIST-<version>-setup.exe` from the
[Releases page](https://github.com/junpei-kariyazono/mist/releases) and run it.
See the [installation guide](docs/manual/01-installation.md) for Windows security
prompts, the ZIP version, and updates.

> [!NOTE]
> The User Manual is written for **MIST v0.2.0**. Some screens and button names differ in the
> current release (v0.2.1). To follow the manual exactly, install
> [v0.2.0](https://github.com/junpei-kariyazono/mist/releases/tag/v0.2.0).

## 🚀 Quick start

![MIST workflow: load sources, select points, save a tree to the project, and export it as LAS](docs/manual/images/workflow-session.png)

> [!IMPORTANT]
> In the current version, import initial tree segmentation results as **one LAS/LAZ file per tree**.
> Wide point clouds (such as unassigned points) can be split into tiles during import
> (**Split into tiles** in the Import window).

1. **New Project** — Create a project.
2. **Import** — Import the LAS/LAZ or PLY files. In the **Project** list, right-click
   a source and choose **Load**.
3. **Start** and **Hide** — Click **Start**, draw a polygon around points that obscure
   the target tree, and right-click to finish. Click **Hide** to hide those points.
   Rotate the view and repeat as needed.
4. **Height Clip** (optional) — Click **Edit**, adjust the height range, and click **Apply**.
   Use **Start** and **Hide** to clear obstructions in that range, then click **Reset**
   under **Height Clip** to see the full tree again.
5. **Create Tree** — Use **Start** to select the target tree’s points, then click
   **Create Tree** to save them as a corrected tree.
6. **Unload All** — Click **Unload All** at the bottom of the **Loaded** list to
   clear the view. The corrected tree stays in the project.
7. **Export** — Select the corrected trees to export.

![Quick start buttons: the numbers match the steps above](fig/quick_start_buttons.png)

See the [Workflow guide](docs/manual/03-workflow.md#step-5-select-and-isolate-one-tree) for detailed selection steps, or
browse the [User Manual](docs/manual.md) for the full workflow and controls.

## 🎬 Demo video

<p align="center">
  <a href="https://youtu.be/KYfKILkBxAU">
    <img src="https://i.ytimg.com/vi/KYfKILkBxAU/maxresdefault.jpg" alt="Watch the MIST tutorial video on YouTube" width="640">
  </a>
</p>

## 💻 Tested on everyday hardware

MIST has been used to process a **1-ha TLS dataset (~64 GB)** with the following hardware:

| Component | Tested configuration |
|-----------|---------------------|
| Processor | Intel Core i5 14400 |
| Memory    | 16 GB RAM           |
| Graphics  | Intel UHD Graphics 730|

> [!TIP]
> Clouds are loaded on demand, so **the full dataset does not need to fit in memory**.
>
> Loading is controlled per file, so we recommend splitting the remaining unsegmented
> point cloud into **small tiles** before import.

## 💬 Help and feedback

Report bugs or ask questions on [GitHub Issues](https://github.com/junpei-kariyazono/mist/issues).
If MIST shows an error or closes unexpectedly, include what you were doing and the newest log file.

<details>
<summary><strong>📋 Where to find your log file</strong></summary>

Paste `%LOCALAPPDATA%\MIST\logs` into the File Explorer address bar, or click
**Open Log Folder** in the error dialog. Attach the newest file to your issue.

</details>

## 📖 Citation

If you use MIST in your research, please cite the software as follows:

> Kariyazono, J., & Kumagai, T. (2026). *MIST: Manual Individual tree Segmentation Tool* (Version 0.2.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.24825386

<details>
<summary>BibTeX</summary>

```bibtex
@software{kariyazono2026mist,
  author    = {Kariyazono, Junpei and Kumagai, Tomo'omi},
  title     = {{MIST}: Manual Individual tree Segmentation Tool},
  year      = {2026},
  version   = {0.2.0},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.24825386},
  url       = {https://doi.org/10.5281/zenodo.24825386}
}
```

</details>

Please cite the specific version of MIST used in your research.

## 🙏 Acknowledgements

The development of MIST began after my research stay at Q-ForestLab, Ghent University, in 2025. MIST was built upon the valuable knowledge and expertise accumulated over the years at Q-ForestLab.

I am deeply grateful to all the wonderful members of Q-ForestLab for their kind support and the great time we shared!

## 📄 License

MIST is distributed under the [GNU General Public License v3](LICENSE).
Third-party library licenses are included in `_internal\THIRD_PARTY_LICENSES.txt`
in the installation folder.

Internal specifications (code layout and project file format) are documented separately in the
[developer guide](docs/developer_guide.md).
