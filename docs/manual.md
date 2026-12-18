<p align="center">
  <img src="../fig/icon.png" alt="MIST logo" width="112">
</p>

<h1 align="center">MIST User Manual</h1>

<p align="center">
  <strong>A 3D tool dedicated to manual correction of individual-tree segmentation results.</strong><br>
  Lightweight and intuitive, it provides the essential tools for the task.
</p>

<p align="center">
  <a href="manual/01-installation.md">📦 Installation</a> ·
  <a href="manual/03-workflow.md">🚀 Workflow</a> ·
  <a href="manual/04-shortcuts.md">⌨️ Shortcuts</a> ·
  <a href="https://youtu.be/KYfKILkBxAU">▶️ Video</a> ·
  <a href="https://github.com/junpei-kariyazono/mist/issues">💬 Get help</a>
</p>

> [!NOTE]
> This manual is written for **MIST v0.2.0**. Some screens and button names differ in the
> current release (v0.2.1). To follow the manual exactly, install
> [v0.2.0](https://github.com/junpei-kariyazono/mist/releases/tag/v0.2.0).

![MIST interface showing point-cloud inspection, polygon selection, and tree isolation in 3D](../fig/mist_overview.png)

## 🎬 Demo video

<p align="center">
  <a href="https://youtu.be/KYfKILkBxAU">
    <img src="https://i.ytimg.com/vi/KYfKILkBxAU/maxresdefault.jpg" alt="Watch the MIST tutorial video on YouTube" width="640">
  </a>
</p>

## 📚 Explore the manual

Read in order for a complete walkthrough, or jump straight to the chapter you need.

| Chapter | Guide | What you'll find |
| :---: | --- | --- |
| 01 | 📦 [Installation](manual/01-installation.md) | System requirements, setup, updates, and uninstalling |
| 02 | 🖥️ [The Main Window](manual/02-interface.md) | Every button and list in the left panel, 3D view, and right panel |
| 03 | 🚀 [Workflow](manual/03-workflow.md) | The whole job step by step, from a new project to exported trees |
| 04 | ⌨️ [Keyboard and Mouse Reference](manual/04-shortcuts.md) | Selection keys, view controls, and mouse actions |
| 05 | 📖 [Glossary](manual/05-glossary.md) | Short definitions of the terms used throughout MIST |

> [!TIP]
> Imported files are **not loaded automatically**. Right-click a source in the **Project**
> list and choose **Load** to show its points in the 3D view.

<details>
<summary><strong>⌨️ Essential controls at a glance</strong></summary>

| Action | Control |
| --- | --- |
| Rotate / pan / zoom | Left-drag / right-drag / mouse wheel |
| Start a selection polygon | <kbd>Space</kbd> |
| Add a corner / finish the polygon | Left-click / right-click |
| Clear / invert the selection | <kbd>D</kbd> / <kbd>I</kbd> |
| Hide selected points | <kbd>H</kbd> |
| Undo the last Hide | <kbd>Ctrl</kbd> + <kbd>Z</kbd> |
| Show all hidden points again | <kbd>R</kbd> |
| Identify the tree under the cursor / show-hide it | Left-click / <kbd>E</kbd> |
| Cancel the current action | <kbd>Esc</kbd> |

See the [full keyboard and mouse reference](manual/04-shortcuts.md) for height clip controls and
right-panel actions.

</details>

## 💬 Help and feedback

Report bugs and ask questions on [GitHub Issues](https://github.com/junpei-kariyazono/mist/issues).
Describe what you were doing and what happened. If MIST shows an error or closes unexpectedly,
include the newest log file.

<details>
<summary><strong>📋 Find and attach a log file</strong></summary>

1. Paste the path below into the File Explorer address bar, or click **Open Log Folder** in
   the error dialog.

   ```text
   %LOCALAPPDATA%\MIST\logs
   ```

2. Attach the newest file to your issue, along with a short description of what you were doing.

</details>

---

📄 MIST is distributed under the [GNU General Public License v3](../LICENSE).
Return to the [project README](../README.md) for the project overview.
