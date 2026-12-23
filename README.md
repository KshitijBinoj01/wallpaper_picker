# wallpaper_picker

A lightweight, Rofi-style floating wallpaper manager for KDE Plasma built with Python, GTK3, and Pillow. It features thumbnail caching, drag-and-drop ordering, keyboard shortcuts, and automatic **pywal + Kitty** terminal color synchronization—plus a background `systemd --user` service to cycle wallpapers continuously even when the GUI is closed.

## Features

- **Rofi-style floating UI:** Frameless, centered, dark translucent window (`Esc` to close, `Enter` to apply).
- **Thumbnail grid & caching:** Fast previews cached in `~/.cache/plasma-wp-picker/thumbs/`.
- **Folder & image management:** Add watched folders or individual images, and remove items from the picker without deleting them from disk.
- **Drag-and-drop reordering:** Arrange your wallpaper queue directly in the grid.
- **Live pywal + Kitty sync:** Automatically updates your Kitty terminal color scheme whenever a wallpaper is applied.
- **Background rotation:** Runs headlessly via `wallcycle.service`, respecting your timer interval, random mode toggle, and manual order from `~/.config/plasma-wp-picker/config.json`.

---

## Requirements

- **KDE Plasma** (uses `plasma-apply-wallpaperimage`)
- **Python 3** with:
  - `PyGObject` / GTK3 (`python-gobject` on Arch, `python3-gi` on Debian/Ubuntu)
  - `Pillow` (`python-pillow` / `python3-pil`)
- **pywal** (`wal`) — optional, for color scheme generation
- **Kitty** terminal (with remote control enabled for live color updates)

---

## Installation

### 1. Place the files in the correct locations

Clone this repository or download the three files, then move them to the paths below:

| File | Destination |
| :--- | :--- |
| `wallpaper_picker.py` | `~/.local/bin/wallpaper_picker.py` |
| `wallcycle` | `~/.local/bin/wallcycle` |
| `wallcycle.service` | `~/.config/systemd/user/wallcycle.service` |

Using the terminal from inside the cloned repo:

```bash
mkdir -p ~/.local/bin ~/.config/systemd/user

cp wallpaper_picker.py ~/.local/bin/
cp wallcycle ~/.local/bin/
cp wallcycle.service ~/.config/systemd/user/
```

### 2. Make the scripts executable

```bash
chmod +x ~/.local/bin/wallpaper_picker.py ~/.local/bin/wallcycle
```

### 3. Enable and start the background service

Reload systemd user units, then enable and start `wallcycle.service` so it runs automatically on login:

```bash
systemctl --user daemon-reload
systemctl --user enable --now wallcycle.service
```

To verify it is running:

```bash
systemctl --user status wallcycle.service
```

---

## Usage

### Launch the GUI
Run the picker from a terminal or bind it to a custom shortcut in **KDE System Settings → Shortcuts → Add Command**:

```bash
~/.local/bin/wallpaper_picker.py
```

### Controls
- **Click / Arrow keys:** Select a wallpaper
- **`Enter`:** Apply the selected wallpaper and update Kitty colors
- **`Esc`:** Close the picker
- **Drag & drop:** Reorder thumbnails in your queue
- **+ Add Folder / + Add Image(s) / Remove:** Manage your wallpaper list
- **Enable Timer / Every (min) / Random:** Configure the background `wallcycle` service live—no service restart required
- **Next Now:** Immediately cycle to the next wallpaper

### Manual CLI Cycle
You can also trigger a single headless wallpaper switch (with pywal + Kitty update) at any time:

```bash
~/.local/bin/wallpaper_picker.py --cycle
```

---

## Configuration & Cache Paths

- **Config:** `~/.config/plasma-wp-picker/config.json`
- **Thumbnail cache:** `~/.cache/plasma-wp-picker/thumbs/`

## Troubleshooting

Check the background service logs if wallpapers aren't rotating as expected:

```bash
journalctl --user -u wallcycle.service -f
```

Confirm the exact service file path systemd is using:

```bash
systemctl --user show -p FragmentPath wallcycle.service
```
