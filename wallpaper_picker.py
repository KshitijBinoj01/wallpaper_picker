#!/usr/bin/env python3
import hashlib
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib
from PIL import Image

CONFIG_DIR = Path.home() / ".config" / "plasma-wp-picker"
CACHE_DIR = Path.home() / ".cache" / "plasma-wp-picker" / "thumbs"
CONFIG_FILE = CONFIG_DIR / "config.json"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

CONFIG_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

DRAG_TARGET = [Gtk.TargetEntry.new("text/plain", Gtk.TargetFlags.SAME_APP, 0)]

APP_CSS = b"""
window {
    background-color: #1e1e2e;
    border: 2px solid #3daee9;
    border-radius: 12px;
}
flowboxchild {
    transition: all 150ms ease;
    border-radius: 6px;
    padding: 3px;
    border: 3px solid transparent;
}
flowboxchild:selected {
    background-color: rgba(61, 174, 233, 0.25);
    border-color: #3daee9;
}
.dragging-source {
    opacity: 0.35;
}
.drop-target-left {
    border-left: 4px solid #3daee9;
    background-color: rgba(61, 174, 233, 0.18);
}
.drop-target-right {
    border-right: 4px solid #3daee9;
    background-color: rgba(61, 174, 233, 0.18);
}
"""


def apply_css():
    provider = Gtk.CssProvider()
    provider.load_from_data(APP_CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(),
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )


def load_config():
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r") as f:
            cfg = json.load(f)
            cfg.setdefault("folders", [])
            cfg.setdefault("images", [])
            cfg.setdefault("hidden", [])
            cfg.setdefault("order", [])
            cfg.setdefault("current_index", 0)
            cfg.setdefault("last_applied", "")
            cfg.setdefault("timer_enabled", False)
            cfg.setdefault("interval_minutes", 30)
            cfg.setdefault("random_mode", True)
            return cfg
    return {
        "folders": [str(Path.home() / "Pictures")],
        "images": [],
        "hidden": [],
        "order": [],
        "current_index": 0,
        "last_applied": "",
        "timer_enabled": False,
        "interval_minutes": 30,
        "random_mode": True,
    }


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


def get_ordered_wallpapers(cfg):
    """Returns all active wallpaper paths, respecting the saved drag-and-drop order."""
    hidden = set(cfg.get("hidden", []))
    found = set()
    discovered = []

    for folder in cfg.get("folders", []):
        p = Path(folder)
        if p.is_dir():
            for item in sorted(p.iterdir()):
                s = str(item)
                if item.is_file() and item.suffix.lower() in IMAGE_EXTS and s not in hidden and s not in found:
                    found.add(s)
                    discovered.append(s)

    for img_str in cfg.get("images", []):
        p = Path(img_str)
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS and img_str not in hidden and img_str not in found:
            found.add(img_str)
            discovered.append(img_str)

    saved_order = [p for p in cfg.get("order", []) if p in found]
    saved_set = set(saved_order)
    return saved_order + [p for p in discovered if p not in saved_set]


def apply_wallpaper(img_path: str):
    env = os.environ.copy()
    env["PATH"] = f"{Path.home() / '.local/bin'}:/usr/local/bin:/usr/bin:/bin:" + env.get("PATH", "")

    # 1. Apply wallpaper to KDE Plasma
    subprocess.Popen(["plasma-apply-wallpaperimage", img_path], env=env)

    # 2. Generate pywal colors & push them to all open Kitty windows
    cmd = (
        f'wal -q -i "{img_path}" -n >/dev/null 2>&1 && '
        f'kitty @ set-colors -a "{Path.home() / ".cache/wal/colors-kitty.conf"}" >/dev/null 2>&1'
    )
    subprocess.Popen(cmd, shell=True, env=env)


def cycle_once():
    """Switches to the next wallpaper based on config (used by timer & --cycle flag)."""
    cfg = load_config()
    wallpapers = get_ordered_wallpapers(cfg)
    if not wallpapers:
        return None

    if cfg.get("random_mode", True):
        choices = [w for w in wallpapers if w != cfg.get("last_applied")] or wallpapers
        chosen = random.choice(choices)
        cfg["current_index"] = wallpapers.index(chosen)
    else:
        idx = cfg.get("current_index", 0) % len(wallpapers)
        chosen = wallpapers[idx]
        cfg["current_index"] = (idx + 1) % len(wallpapers)

    cfg["last_applied"] = chosen
    save_config(cfg)
    apply_wallpaper(chosen)
    return chosen


def get_thumbnail_path(img_path: Path) -> Path:
    digest = hashlib.md5(str(img_path).encode()).hexdigest()
    thumb_path = CACHE_DIR / f"{digest}.jpg"
    if not thumb_path.exists():
        try:
            with Image.open(img_path) as im:
                im = im.convert("RGB")
                im.thumbnail((220, 124))
                im.save(thumb_path, "JPEG", quality=80)
        except Exception:
            return img_path
    return thumb_path


class WallpaperPicker(Gtk.Window):
    def __init__(self):
        super().__init__(title="Wallpaper Picker")

        # --- Rofi-style Floating Centered Box ---
        self.set_default_size(920, 560)
        self.set_resizable(False)
        self.set_decorated(False)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
        self.set_keep_above(True)

        # Esc to close, Enter to apply
        self.connect("key-press-event", self.on_key_press)

        apply_css()

        self.config = load_config()
        self.selected_path = None
        self.timer_source_id = None
        self.insert_after = False

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        vbox.set_margin_top(14)
        vbox.set_margin_bottom(14)
        vbox.set_margin_start(14)
        vbox.set_margin_end(14)
        self.add(vbox)

        # --- Top Toolbar ---
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vbox.pack_start(toolbar, False, False, 0)

        btn_add_folder = Gtk.Button(label="+ Add Folder")
        btn_add_folder.connect("clicked", self.on_add_folder)
        toolbar.pack_start(btn_add_folder, False, False, 0)

        btn_add_image = Gtk.Button(label="+ Add Image(s)")
        btn_add_image.connect("clicked", self.on_add_images)
        toolbar.pack_start(btn_add_image, False, False, 0)

        btn_remove = Gtk.Button(label="Remove")
        btn_remove.connect("clicked", self.on_remove_selected)
        toolbar.pack_start(btn_remove, False, False, 0)

        self.status_label = Gtk.Label(label="Enter to apply • Drag to reorder • Esc to close")
        toolbar.pack_start(self.status_label, True, True, 0)

        btn_apply = Gtk.Button(label="Apply Wallpaper")
        btn_apply.get_style_context().add_class("suggested-action")
        btn_apply.connect("clicked", self.on_apply_clicked)
        toolbar.pack_end(btn_apply, False, False, 0)

        # --- Scrollable Thumbnail Grid ---
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.flowbox = Gtk.FlowBox()
        self.flowbox.set_valign(Gtk.Align.START)
        self.flowbox.set_max_children_per_line(4)
        self.flowbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flowbox.connect("selected-children-changed", self.on_selection_changed)
        scroll.add(self.flowbox)
        vbox.pack_start(scroll, True, True, 0)

        # --- Bottom Timer Toolbar ---
        timer_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        timer_bar.set_margin_top(4)
        vbox.pack_start(timer_bar, False, False, 0)

        self.chk_timer = Gtk.CheckButton(label="Enable Timer")
        self.chk_timer.set_active(self.config.get("timer_enabled", False))
        self.chk_timer.connect("toggled", self.on_timer_settings_changed)
        timer_bar.pack_start(self.chk_timer, False, False, 0)

        lbl_interval = Gtk.Label(label="Every (min):")
        timer_bar.pack_start(lbl_interval, False, False, 0)

        self.spin_interval = Gtk.SpinButton.new_with_range(1, 1440, 1)
        self.spin_interval.set_value(self.config.get("interval_minutes", 30))
        self.spin_interval.connect("value-changed", self.on_timer_settings_changed)
        timer_bar.pack_start(self.spin_interval, False, False, 0)

        self.chk_random = Gtk.CheckButton(label="Random")
        self.chk_random.set_active(self.config.get("random_mode", True))
        self.chk_random.connect("toggled", self.on_timer_settings_changed)
        timer_bar.pack_start(self.chk_random, False, False, 0)

        btn_next = Gtk.Button(label="Next Now")
        btn_next.connect("clicked", self.on_next_clicked)
        timer_bar.pack_end(btn_next, False, False, 0)

        self.load_wallpapers()
        self.restart_internal_timer()

    def on_key_press(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            Gtk.main_quit()
            return True
        elif event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.on_apply_clicked(None)
            return True
        return False

    def load_wallpapers(self):
        for child in self.flowbox.get_children():
            self.flowbox.remove(child)

        wallpapers = get_ordered_wallpapers(self.config)
        self.config["order"] = wallpapers
        save_config(self.config)

        for img_str in wallpapers:
            img_path = Path(img_str)
            thumb_path = get_thumbnail_path(img_path)
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    str(thumb_path), 195, 110, True
                )
                image_widget = Gtk.Image.new_from_pixbuf(pixbuf)

                child = Gtk.FlowBoxChild()
                child.wallpaper_path = img_str

                event_box = Gtk.EventBox()
                event_box.wallpaper_path = img_str
                event_box.thumb_pixbuf = pixbuf
                event_box.parent_child = child
                event_box.add(image_widget)

                event_box.drag_source_set(
                    Gdk.ModifierType.BUTTON1_MASK, DRAG_TARGET, Gdk.DragAction.MOVE
                )
                event_box.drag_dest_set(
                    Gtk.DestDefaults.ALL, DRAG_TARGET, Gdk.DragAction.MOVE
                )
                event_box.connect("drag-begin", self.on_drag_begin)
                event_box.connect("drag-end", self.on_drag_end)
                event_box.connect("drag-motion", self.on_drag_motion)
                event_box.connect("drag-leave", self.on_drag_leave)
                event_box.connect("drag-data-get", self.on_drag_data_get)
                event_box.connect("drag-data-received", self.on_drag_data_received)

                child.add(event_box)
                self.flowbox.add(child)
            except Exception as e:
                print(f"Failed to load {img_str}: {e}")
                continue

        self.flowbox.show_all()

    # --- Drag & Drop Handlers with Visual Feedback ---
    def on_drag_begin(self, widget, drag_context):
        Gtk.drag_set_icon_pixbuf(drag_context, widget.thumb_pixbuf, 40, 25)
        widget.parent_child.get_style_context().add_class("dragging-source")

    def on_drag_end(self, widget, _drag_context):
        widget.parent_child.get_style_context().remove_class("dragging-source")

    def on_drag_motion(self, widget, drag_context, x, _y, time):
        alloc = widget.get_allocation()
        ctx = widget.parent_child.get_style_context()
        ctx.remove_class("drop-target-left")
        ctx.remove_class("drop-target-right")

        if x > alloc.width / 2:
            self.insert_after = True
            ctx.add_class("drop-target-right")
        else:
            self.insert_after = False
            ctx.add_class("drop-target-left")

        Gdk.drag_status(drag_context, Gdk.DragAction.MOVE, time)
        return True

    def on_drag_leave(self, widget, _drag_context, _time):
        ctx = widget.parent_child.get_style_context()
        ctx.remove_class("drop-target-left")
        ctx.remove_class("drop-target-right")

    def on_drag_data_get(self, widget, _drag_context, data, _info, _time):
        data.set_text(widget.wallpaper_path, -1)

    def on_drag_data_received(self, widget, _drag_context, x, _y, data, _info, _time):
        ctx = widget.parent_child.get_style_context()
        ctx.remove_class("drop-target-left")
        ctx.remove_class("drop-target-right")

        src_path = data.get_text()
        dst_path = widget.wallpaper_path
        if not src_path or src_path == dst_path:
            return

        order = self.config.get("order", [])
        if src_path in order and dst_path in order:
            order.remove(src_path)
            dst_idx = order.index(dst_path)
            alloc = widget.get_allocation()
            if x > alloc.width / 2:
                dst_idx += 1
            order.insert(dst_idx, src_path)
            self.config["order"] = order
            save_config(self.config)
            self.load_wallpapers()
            self.status_label.set_text("Order updated")

    # --- Timer Controls ---
    def on_timer_settings_changed(self, _widget):
        self.config["timer_enabled"] = self.chk_timer.get_active()
        self.config["interval_minutes"] = int(self.spin_interval.get_value())
        self.config["random_mode"] = self.chk_random.get_active()
        save_config(self.config)
        self.restart_internal_timer()

    def restart_internal_timer(self):
        if self.timer_source_id is not None:
            GLib.source_remove(self.timer_source_id)
            self.timer_source_id = None

        if self.config.get("timer_enabled", False):
            ms = int(self.config.get("interval_minutes", 30)) * 60 * 1000
            self.timer_source_id = GLib.timeout_add(ms, self.on_timer_tick)

    def on_timer_tick(self):
        chosen = cycle_once()
        if chosen:
            self.config = load_config()
            self.status_label.set_text(f"Auto-applied: {Path(chosen).name}")
        return True

    def on_next_clicked(self, _button):
        chosen = cycle_once()
        if chosen:
            self.config = load_config()
            self.status_label.set_text(f"Applied: {Path(chosen).name}")

    # --- Standard Actions ---
    def on_selection_changed(self, flowbox):
        selected = flowbox.get_selected_children()
        if not selected:
            return
        self.selected_path = selected[0].wallpaper_path
        self.status_label.set_text(Path(self.selected_path).name)

    def on_apply_clicked(self, _button):
        if not self.selected_path:
            return
        self.config["last_applied"] = self.selected_path
        if self.selected_path in self.config["order"]:
            self.config["current_index"] = (
                self.config["order"].index(self.selected_path) + 1
            ) % len(self.config["order"])
        save_config(self.config)
        apply_wallpaper(self.selected_path)
        self.status_label.set_text(f"Applied: {Path(self.selected_path).name}")

    def on_add_folder(self, _button):
        dialog = Gtk.FileChooserDialog(
            title="Select Wallpaper Folder",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )
        if dialog.run() == Gtk.ResponseType.OK:
            folder = dialog.get_filename()
            if folder not in self.config["folders"]:
                self.config["folders"].append(folder)
                save_config(self.config)
                self.load_wallpapers()
        dialog.destroy()

    def on_add_images(self, _button):
        dialog = Gtk.FileChooserDialog(
            title="Select Wallpaper Image(s)",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.set_select_multiple(True)
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK,
        )

        img_filter = Gtk.FileFilter()
        img_filter.set_name("Images")
        for ext in IMAGE_EXTS:
            img_filter.add_pattern(f"*{ext}")
            img_filter.add_pattern(f"*{ext.upper()}")
        dialog.add_filter(img_filter)

        if dialog.run() == Gtk.ResponseType.OK:
            changed = False
            for img_path in dialog.get_filenames():
                if img_path in self.config["hidden"]:
                    self.config["hidden"].remove(img_path)
                    changed = True
                if img_path not in self.config["images"]:
                    self.config["images"].append(img_path)
                    changed = True
            if changed:
                save_config(self.config)
                self.load_wallpapers()
        dialog.destroy()

    def on_remove_selected(self, _button):
        if not self.selected_path:
            return
        changed = False
        if self.selected_path in self.config["images"]:
            self.config["images"].remove(self.selected_path)
            changed = True
        if self.selected_path in self.config["order"]:
            self.config["order"].remove(self.selected_path)
            changed = True
        if self.selected_path not in self.config["hidden"]:
            self.config["hidden"].append(self.selected_path)
            changed = True

        if changed:
            save_config(self.config)
            self.selected_path = None
            self.status_label.set_text("Removed from picker")
            self.load_wallpapers()


if __name__ == "__main__":
    if "--cycle" in sys.argv:
        cycle_once()
        sys.exit(0)

    win = WallpaperPicker()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
