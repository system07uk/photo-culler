# Photo Culler User Manual

> A desktop tool for tidying up photos from digital cameras and phones
> (RAW/JPG duplicates · folders by capture date · bulk deletion of reject folders)

한국어 메뉴얼: [사용자_메뉴얼.md](사용자_메뉴얼.md)

---

## Contents

1. [Introduction](#1-introduction)
2. [Installing and running](#2-installing-and-running)
3. [The window](#3-the-window)
4. [Tab 1: Duplicates (RAW+JPG)](#4-tab-1-duplicates-rawjpg)
5. [Tab 2: Delete folders](#5-tab-2-delete-folders)
6. [Tab 3: Sort by date](#6-tab-3-sort-by-date)
7. [Common features](#7-common-features)
8. [Supported file formats](#8-supported-file-formats)
9. [Frequently asked questions](#9-frequently-asked-questions)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Introduction

**Photo Culler** handles three chores of photo housekeeping in one window.

| Tab | What it does | When to use it |
|----|---------|-----------|
| **Duplicates (RAW+JPG)** | Finds JPG/HEIC files with the same name as a RAW file and sends them to the Recycle Bin | You shot RAW+JPG and want to delete only the JPGs |
| **Delete folders** | Clears out whole folders with a given name (`D` by default) | You collect rejects in a folder and want to delete them in one go |
| **Sort by date** | Moves files into folders such as `YY_MMDD` by EXIF capture date | You want a mixed pile of photos sorted by day |

**Main points**

- 🖼️ **Thumbnail previews**: check with your eyes before deleting (RAW, HEIC and video included)
- 🗑️ **Safe deletion**: files go to the **Recycle Bin**, not permanent deletion (they can be restored). Where there is no Recycle Bin (network folders, USB sticks, SD cards) the program **says so and asks again**
- ⚡ **Background work**: the window does not freeze while scanning or analyzing
- ☁️ **Cloud files**: online-only files that have not been downloaded yet (OneDrive and the like) are marked

### Language

The program has a Korean and an English interface. On first start it follows the Windows display language: Korean on a Korean Windows, English otherwise. To change it, open **[⚙ Settings]** at the top right, choose **언어 / Language**, and press Save. The window is rebuilt in the new language at once; scan results on screen are cleared, but your options and the undo history of the Sort by date tab are kept. The language cannot be changed while a task is running.

---

## 2. Installing and running

### Option A. The exe (recommended)

Download `PhotoCuller.exe` from the GitHub Releases page and run it. No installation and no Python are needed.

### Option B. Run with Python

Install the packages first.

```bash
pip install PySide6 rawpy pillow pillow-heif send2trash exifread
```

For video thumbnails, also:

```bash
pip install imageio-ffmpeg
```

Then run:

```bash
python photo_culler.py
```

### Option C. Build the exe yourself (Windows)

**Double-click `build.bat`** in the program folder. When it finishes, `dist\PhotoCuller.exe` has been created.

What `build.bat` takes care of:

| Item | Details |
|------|------|
| Virtual environment | Uses the Python in `C:\PY_venvs\RAW_JPG\venv` (if it does not exist, the `python` on the system PATH) |
| PyInstaller | Installed automatically if missing |
| Icons | `icon.ico` → icon of the exe file · `icon.png` → window and taskbar icon (a warning only if a file is missing) |
| Version information | `version_info.txt` is embedded in the exe (shows publisher and version, reduces false alarms from antivirus and SmartScreen) |
| Bundled packages | All resources of `pillow_heif` and `rawpy` (for HEIC and RAW thumbnails) |
| Manuals | Both manuals (Korean and English) are converted to HTML and bundled |
| Build work folder | A local temp folder outside OneDrive (avoids sync locks) |

### The blue "Windows protected your PC" warning (SmartScreen)

An exe without a code-signing certificate may trigger a SmartScreen warning the first time it runs. It does not mean a virus was found; it means "this program is not widely known yet".

**To run it:** click **[More info]** in the warning, then **[Run anyway]**.

- For an exe downloaded from the internet you can also right-click the file → **Properties** → tick **"Unblock"** at the bottom → OK.

> **Note:** the program still runs if some packages are missing. The related feature (RAW thumbnails, HEIC, video, Recycle Bin) is then limited, and the status bar at the bottom shows `Not installed: ...`.

---

## 3. The window

There are three tabs at the top.

```
┌──────────────────────────────────────────────────────────────┐
│  Duplicates (RAW+JPG)  │  Delete folders  │  Sort by date     │
├──────────────────────────────────────────────────────────────┤
│  [Choose folder]  path…          [Include subfolders] [Scan]  │
│                                                                │
│        (thumbnail previews, grouped by folder)                 │
│                                                                │
│  [Select all][Select none]   status message   [action button] │
└──────────────────────────────────────────────────────────────┘
```

- The **last folder you chose** is remembered and filled in the next time you start.
- Each tab works on its own.

---

## 4. Tab 1: Duplicates (RAW+JPG)

When you shoot RAW, many cameras also save a JPG with the same name (for example `IMG_1234.CR3` + `IMG_1234.JPG`). This tab finds **ordinary images (JPG, HEIC and so on) that have a RAW partner** and shows them as candidates for deletion.

### Steps

1. Press **[Choose folder]** and pick the folder with your photos.
2. Decide whether to tick **[Include subfolders]** (on by default).
3. Press **[Scan]**.
4. The candidate JPGs appear as thumbnails, **grouped by folder**. The checkbox under each file name is **ticked (to be deleted)** by default.
5. **Untick** the files you want to keep.
6. Press **[Send selected to Recycle Bin]**. After a confirmation, the files are moved to the Recycle Bin.

### Rules

- Only ordinary images whose file name (without extension) is **the same** as a **RAW file in the same folder** become candidates.
- RAW files themselves are never offered for deletion.
- A JPG on its own, without a RAW partner, is not a candidate.
- This includes not only JPGs made by the camera but also **JPGs exported later from an editing program**, if they have the same name in the same folder. Keep exports you want to save in a separate folder such as `Export`.
- If the RAW file has disappeared since the scan, its JPG is kept.

### Buttons

| Button | What it does |
|------|------|
| Select all / Select none | Ticks or unticks all candidates at once |
| Send selected to Recycle Bin | Moves the ticked files to the Recycle Bin (asks first) |

> ✅ **Safety:** deleted files can be restored from the Recycle Bin. After deleting, the list is scanned again automatically.
>
> ⚠️ **Network folders, USB sticks and SD cards have no Recycle Bin.** There the program asks separately whether to delete permanently; if you agree, the files cannot be restored. If the Recycle Bin is turned off, or a file is too large for it, the file is not deleted and is reported as failed.

---

## 5. Tab 2: Delete folders

Put your rejects in subfolders with a fixed name (`D` by default), and clear all of those folders in one go.

### The folder name box

- Type any folder name in the **Folder name** box at the top (default `D`).
- For example `trash` or `reject`: every **subfolder with exactly that name** is found (case is ignored).
- Pressing **Enter** in the box starts the scan.
- A folder of the same name **inside** a found folder (`D\D`) is not counted separately. It is deleted together with the outer one.
- The name is saved and kept for the next start.
- Characters that are not allowed in folder names (`\ / : * ? " < > |`) cannot be used.

### Steps

1. Pick the top folder with **[Choose folder]**.
2. Type the folder name to look for (or leave the default `D`).
3. Press **[Scan]** (or Enter in the box). All folders of that name below the top folder are found, each with its **number of files, total size** and **previews of its contents**.
4. Use the checkbox in each folder header to choose the folders to delete (all are ticked by default).
5. Clear them with one of the two methods below.

### Two ways to clear

| Method | Button | Description |
|------|------|------|
| **Recycle Bin** | `Send selected folders to Recycle Bin` | Moves the chosen folders, with everything inside (RAW files too), to the Recycle Bin (can be restored). Where there is no Recycle Bin, asks separately about permanent deletion |
| **.bat export** | `Export rd commands (.bat)` | Saves `rd /s /q` delete commands as a batch file. Check the file, then run it yourself |

> ⚠️ **Caution:** the `.bat` method **deletes permanently** (it does not use the Recycle Bin). Always check the contents before you run it. If you are not sure, use the Recycle Bin method.

### Status line

The bottom shows `Total: N folders · files · size`, and when only some folders are ticked, a `Selected: …` part as well.

---

## 6. Tab 3: Sort by date

Reads the **capture date** of photos and videos and moves them into date folders. You can choose the folder name format.

### Folder format

Choose one of four in the **Folder format** drop-down. The choice is saved for the next start.

| Format | Example | Description |
|------|------|------|
| `YY_MMDD` | `25_0630` | Two-digit year + month and day (default) |
| `YYYY-MM-DD` | `2025-06-30` | ISO date |
| `YYYY/MM` | `2025\06` | A **month folder inside a year folder** |
| `YYYY/MM/DD` | `2025\06\30` | Three levels: **year → month → day** |

If you change the format after an analysis, the preview is updated at once; there is **no need to analyze again**.

### How the capture date is read

1. **Photos**: `DateTimeOriginal` in the EXIF data. If only one file of a RAW+JPG pair can be read, both use that date
2. **Videos (mp4/mov and so on)**: the creation time stored in the file (it is stored in UTC, so it is **converted to the PC's local time** before the date is taken)
3. If neither exists: the save time written in the photo, or the **file's modified time**, is used instead

Online-only (cloud) files are not opened. They are left out together with their partner files, and the status line shows how many. Download them, then analyze again.

> ⚠️ For files where the modified time was used, the date under the thumbnail is shown in **yellow with `(modified)`**, and the status line counts them as `no capture date: N`. For files copied from another drive the modified time may be the day of copying, not the real capture date, so check such files before moving.

### Steps

1. Pick the folder to sort with **[Choose folder]**.
2. Decide on **[Include subfolders]**.
3. Press **[Analyze]**. The capture dates are read and the **move plan** is shown as a preview. (EXIF is read for every file, so this can take a while.)
4. Each card shows a thumbnail, the file name and the capture date and time, **grouped by destination date folder**.
5. Switch **Sort** between `By name` and `By capture date` to check.
6. Press **[Run (move into date folders)]**. After a confirmation, the files are moved.

### Rules

- The date folders are created **inside** the chosen folder (created if they do not exist).
- Files that are already in the right place are skipped.
- **Files of the same name in one folder (RAW, JPG, video) and their edit files (`.xmp` `.aae` `.thm` `.wav` `.dop` `.pp3`) move as one set** and get the same number when numbering is needed.
- Two photos of the same name whose capture dates are known and different are not a set; each goes to its own date.
- If any file of a set is in use and cannot be moved, the whole set stays where it was.
- It is a move, not a copy: the originals end up in the new folders.
- **Old date folders that became empty are removed** after the move (for example when re-sorting from `25_0630` to `2025-06-30`). Only folders whose name is a date format are touched; ordinary folders you made yourself (`Trip` and so on) are never deleted, even when empty.

### When a file of the same name already exists (conflicts)

If the destination already has a file of the same name, a **dialog compares the size and modified date of the two files** and lets you choose what to do.

| Button | What happens |
|------|------|
| **Overwrite** | The existing file is **sent to the Recycle Bin**, then the file is moved (a mistake can be undone from the Recycle Bin). Not offered where there is no Recycle Bin, or where the photo would end up beside the RAW or edit file of another photo |
| **Rename and move** (default) | A free number is added, as in `IMG_1234 (2).jpg`, and both are kept |
| **Skip** | This file and its partners are not moved and stay where they are |
| **Cancel (stop)** | The move does not start (all questions come before the first move, so nothing has been moved) |

- Tick **"Apply to all remaining conflicts"** to handle later conflicts the same way without asking.
- The final dialog sums up how many files were moved, skipped or failed.
- When **files that are moved together** have the same name (same-name files from different subfolders), they are numbered without asking, and both are kept.
- Photos with different capture times are also numbered when sharing a name would make them **look like a RAW+JPG pair**.

### Undo

If a move was a mistake, the **[Undo last move]** button puts the files back.

- Every move records (original location → new location).
- The button returns the **most recent move** to where it was, and removes date folders that became empty.
- After several moves, press the button repeatedly to undo them **one after another**.
- If a file of the same name has appeared in the original location, the file and its partners are put back with the same number, such as `(2)`, and you are told. If a moved file was moved again from outside, it is skipped.
- Files that are in use can be retried, or skipped so that you can go on to the earlier move.

> ⚠️ **Limit:** the move history is kept only while the program is running. After you close the program, earlier moves cannot be undone.

---

## 7. Common features

### Thumbnail previews

- For RAW files the embedded preview is used first; if there is none, the file is decoded at half size.
- HEIC/HEIF (iPhone photos) can be previewed too (needs `pillow-heif`).
- For videos one frame is extracted with `ffmpeg` or OpenCV. Without a backend, a ▶ play tile is shown.

### Icons

| Icon | Meaning |
|--------|------|
| ☁ (blue) | **Online-only (cloud) file**, not downloaded yet. Download it, then analyze again |
| ⚠ (red) | The thumbnail could not be made (damaged file, unsupported format and so on). Hover to see the reason |

### Right-click menu

**Right-click** a thumbnail or a folder header for:

- **Show in Explorer / Open folder in Explorer**: opens the location in Windows Explorer
- **Copy path**: copies the full path to the clipboard

### Progress and cancelling

- Scanning, analyzing and thumbnail loading, and also **moving files, sending to the Recycle Bin and undoing**, all run in the background, so the window does not freeze. A **progress bar** is shown at the bottom (it moves back and forth until the total is known).
- While one tab is moving or deleting files, the other tabs cannot start a task.
- If you close the window while files are being moved or deleted, the program asks whether to stop.
- While a task is running, the Scan/Analyze button turns into **[Cancel]**. If you cancel during a move or deletion, you are told how many files were handled up to then; a move can be put back with [Undo last move].

### Display limits (⚙ Settings)

To keep the program from slowing down with too many thumbnails, there is a limit on how many are shown. Change it in **[⚙ Settings]** at the top right.

| Setting | Default | Description |
|------|:---:|------|
| Thumbnail limit | 2,000 | Thumbnails shown at once in the Duplicates and Sort by date tabs |
| Previews per folder | 200 | Previews per folder in the Delete folders tab |

- When a limit is exceeded you are told so. **The move in Sort by date and the folder deletion always cover everything, whether shown or not.** (Only in Duplicates are the shown items the ones that are deleted.)
- Changes apply from the next scan or analysis.

### Help, About and the error log

- **[? Help]** at the top right opens this manual in your browser (it is bundled in the exe).
- **[ℹ About]** at the top right shows the version, the address for bug reports (GitHub), the location of the error log, and the open-source libraries used with their licenses.
- An unexpected error is written to `%APPDATA%\PhotoCuller\error.log`. Attaching this file to a report on GitHub Issues makes it faster to find the cause.

### Remembered folder and syncing between tabs

- Choosing a folder in one tab **applies it to the other two at once** (handy for going from culling to sorting by date).
- The last folder is saved and kept when you start the program again.
- When you **change to a different folder**, the earlier scan and analysis results of each tab are cleared, and a scan in progress is cancelled. Scan or analyze again in the new folder.

---

## 8. Supported file formats

### RAW (never offered for deletion in the Duplicates tab)

Deleting whole folders also deletes the RAW files inside them.

`CR2 CR3 CRW` (Canon) · `NEF NRW` (Nikon) · `ARW SRF SR2` (Sony) · `RAF` (Fujifilm) · `ORF ORI` (Olympus/OM) · `RW2` (Panasonic) · `PEF PTX` (Pentax) · `DNG` (Adobe/iPhone ProRAW/Leica) · `RWL RAW` (Leica) · `3FR FFF` (Hasselblad) · `IIQ` (Phase One) · `X3F` (Sigma) · `GPR` (GoPro) · `SRW` (Samsung) · `KDC DCR` (Kodak) · `MRW` (Minolta) · `MEF` (Mamiya)

### Ordinary images (candidates for deletion when they have a RAW partner)

`JPG JPEG JPE JFIF` · `HEIC HEIF HIF` · `PNG BMP GIF WEBP` · `TIF TIFF`

### Video (sorted by date)

`MP4 MOV M4V` · `3GP 3G2` · `MTS M2TS TS` · `AVI MPG MPEG WMV` · `MKV WEBM INSV`

> To change the supported extensions, edit the `RAW_EXTS`, `REG_IMG_EXTS` and `VIDEO_EXTS` lists near the top of `photo_culler.py`.

---

## 9. Frequently asked questions

**Q. Can a RAW file be deleted by mistake?**
Not in the Duplicates tab: it offers **ordinary images (JPG and so on) only**. The Delete folders tab deletes everything in the folders you choose, RAW files included.

**Q. Can I get deleted files back?**
Files sent to the Recycle Bin, yes: restore them from there. Files on network folders, USB sticks or SD cards that you agreed to delete permanently, no. The `rd` deletion of the `.bat` export is permanent and hard to undo.

**Q. What does the date folder name `25_0630` mean?**
It is the `YY_MMDD` format and means **30 June 2025**. In the Folder format drop-down you can switch to `YYYY-MM-DD`, `YYYY/MM` (year/month nested) or `YYYY/MM/DD` (year/month/day nested).

**Q. I ran Sort by date by mistake. Can I undo it?**
Yes. The **[Undo last move]** button in the same tab puts the most recent move back. The history is lost when you close the program, so undo before closing.

**Q. Can I change the reject folder name `D`?**
Type the name you want in the **Folder name** box at the top of the Delete folders tab. It is saved for the next start.

**Q. Scanning takes a long time.**
Many files, or reading EXIF data and thumbnails, take time. The work runs in the background and the progress (`N/total`) is shown at the bottom.

**Q. How do I switch between Korean and English?**
**[⚙ Settings]** → **언어 / Language** → Save. See [Language](#language).

---

## 10. Troubleshooting

| Symptom | Cause / fix |
|------|-------------|
| Status bar shows `Not installed: rawpy …` | The package is missing. Install it, for example `pip install rawpy` |
| No RAW thumbnails | `rawpy` is missing, or the RAW format is not supported. `pip install rawpy` |
| No HEIC thumbnails | `pillow-heif` is missing. `pip install pillow-heif` |
| Video thumbnails show only a ▶ icon | No ffmpeg backend. `pip install imageio-ffmpeg` |
| Nothing goes to the Recycle Bin | `send2trash` is missing. `pip install send2trash` |
| A ☁ icon appears | An online-only file (OneDrive and the like). Download it in Explorer, then scan again |
| A ⚠ icon appears | Damaged file or unsupported format. Hover to see the reason |
| The window seems frozen | A large scan may be running. Check the progress at the bottom and wait a little |
| Blue warning when starting the exe | SmartScreen. [More info] → [Run anyway], or "Unblock" in the file properties (see chapter 2) |
| The program closes suddenly | Check `%APPDATA%\PhotoCuller\error.log`. Attach it when you report the problem |
| Only some thumbnails are shown | The display limit was exceeded. Raise it in ⚙ Settings, or scan folder by folder |

---

*This manual describes `photo_culler.py`.*
