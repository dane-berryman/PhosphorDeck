"""Keyboard commands and GTK dialogs shared between the three player windows."""

import math, random, threading
from pathlib import Path
from urllib.parse import urlparse, unquote
from gi.repository import Gdk, Gtk, GLib, Gst
import playlists, skins, youtube


class Commands:
    def seek(self, seconds):
        if (
            not self.current_track
            or self.state == Gst.State.NULL
            or not math.isfinite(seconds)
        ):
            return
        duration = self.current_track[2]
        if not duration:
            return
        seconds = max(0, min(seconds, duration))
        if self.player.seek_simple(
            Gst.Format.TIME, Gst.SeekFlags.FLUSH, int(seconds * Gst.SECOND)
        ):
            self.pos = seconds
            if self.controls:
                self.controls.Seeked(int(seconds * 1e6))

    def fade(self):
        if self.state != Gst.State.PLAYING:
            return self.stop()
        self.cancel_fade()
        remaining = 40

        def step():
            nonlocal remaining
            remaining -= 1
            self.player.props.volume = self.vol * remaining / 40
            if remaining:
                return True
            self.fade_timer = None
            self.stop()
            return False

        self.fade_timer = GLib.timeout_add(50, step)

    def cancel_fade(self):
        if self.fade_timer:
            GLib.source_remove(self.fade_timer)
            self.fade_timer = None
        self.player.props.volume = self.vol

    def toggle_panel(self, i):
        if i == 0:
            self.fold[0] = not self.fold[0]
        else:
            self.visible_panels[i] ^= 1
        self.layout()

    def reorder(self, shuffle):
        if not self.items:
            return
        row = self.items[self.index]
        marked = {id(self.items[i]) for i in self.selected}
        if shuffle:
            random.shuffle(self.items)
        else:
            self.items.reverse()
        self.selected = {i for i, r in enumerate(self.items) if id(r) in marked}
        self.index = next(i for i, r in enumerate(self.items) if r is row)
        self.offset = max(0, min(len(self.items) - self.playlist_rows, self.index - self.playlist_rows // 2))
        self.played.clear()

    def new_queue(self):
        self.stop()
        self.items.clear()
        self.selected.clear()
        self.played.clear()
        self.index = self.offset = 0

    def dialog(self, title, ok=None):
        d = Gtk.Dialog(
            title=title,
            transient_for=next((w for w in self.windows if w.is_active()), self),
            modal=True,
            destroy_with_parent=True,
        )
        d.set_border_width(12)
        d.get_content_area().set_spacing(8)
        d.add_button(
            self.tr("Cancel") if ok else self.tr("Close"), Gtk.ResponseType.CANCEL
        )
        if ok:
            d.add_button(ok, Gtk.ResponseType.OK)
            d.set_default_response(Gtk.ResponseType.OK)
        return d

    def prompt(self, title):
        d = self.dialog(title, self.tr("Open"))
        entry = Gtk.Entry(width_chars=38, activates_default=True)
        d.get_content_area().add(entry)
        d.show_all()
        entry.grab_focus()
        value = entry.get_text().strip() if d.run() == Gtk.ResponseType.OK else ""
        d.destroy()
        return value

    def timestamp(self):
        value = self.prompt(self.tr("Jump to time (h:mm:ss, mm:ss or seconds)"))
        if not value:
            return
        try:
            parts = value.split(":")
            if len(parts) > 3 or not all(t.isdecimal() for t in parts):
                raise ValueError
            self.seek(float(sum(int(t) * 60**i for i, t in enumerate(reversed(parts)))))
        except (ValueError, OverflowError):
            self.info = self.tr("Invalid time")

    def stream(self):
        url = self.prompt(self.tr("Open YouTube playlist, video or stream URL"))
        if not url:
            return
        try:
            u = urlparse(url)
            if (
                u.scheme not in ("http", "https")
                or not u.hostname
                or any(c.isspace() for c in url)
            ):
                raise ValueError
            if youtube.is_youtube(url):
                return self.youtube.open(url)
            self.items.append([url, u.hostname, 0])
            self.play(len(self.items) - 1)
        except ValueError:
            self.info = self.tr("Enter a valid HTTP or HTTPS URL")

    def search(self, library=False):
        if library and getattr(self, "library_dialog", None):
            self.library_dialog.destroy()
            return
        d = self.dialog(
            self.tr("Media library") if library else self.tr("Jump to file"),
            self.tr("Play"),
        )
        d.set_default_size(510, 420)
        box = d.get_content_area()
        entry = Gtk.SearchEntry()
        entry.connect("stop-search", lambda *_: d.response(Gtk.ResponseType.CANCEL))
        box.pack_start(entry, False, False, 0)
        store = Gtk.ListStore(str, int)
        view = Gtk.TreeView(model=store, headers_visible=False)
        view.append_column(Gtk.TreeViewColumn("", Gtk.CellRendererText(), text=0))
        scroll = Gtk.ScrolledWindow()
        scroll.add(view)
        box.pack_start(scroll, True, True, 0)
        rows = list(self.items)

        def refresh(*_):
            store.clear()
            q = entry.get_text().casefold()
            for i, (uri, name, _) in enumerate(rows):
                if q in name.casefold() or q in unquote(uri).casefold():
                    store.append([name, i])
            if len(store):
                view.set_cursor(0)

        def accept(*_):
            d.response(Gtk.ResponseType.OK)

        entry.connect("changed", refresh)
        entry.connect("activate", accept)
        view.connect("row-activated", accept)
        if library:
            self.library_dialog = d

            def add(_):
                fc = Gtk.FileChooserDialog(
                    title=self.tr("Add folder…"),
                    transient_for=d,
                    action=Gtk.FileChooserAction.SELECT_FOLDER,
                )
                fc.add_buttons(
                    self.tr("Cancel"),
                    Gtk.ResponseType.CANCEL,
                    self.tr("Add"),
                    Gtk.ResponseType.OK,
                )
                if fc.run() == Gtk.ResponseType.OK:
                    path = fc.get_filename()
                    if path not in self.folders:
                        self.folders.append(path)
                    scan()
                fc.destroy()

            def scan():
                def loaded(files):
                    if self.library_dialog is d:
                        rows[:] = [[u, n, 0] for u, n in files.items()]
                        refresh()

                def worker():
                    files = {r[0]: r[1] for r in self.items}
                    for folder in self.folders.copy():
                        for p in Path(folder).rglob("*"):
                            if p.suffix.lower() in playlists.audio and p.is_file():
                                files.setdefault(p.as_uri(), p.stem)
                    GLib.idle_add(loaded, files)

                threading.Thread(target=worker, daemon=True).start()

            btn = Gtk.Button(label=self.tr("Add folder…"))
            btn.connect("clicked", add)
            box.pack_start(btn, False, False, 0)
            d.connect(
                "key-press-event",
                lambda w, e: (
                    (d.response(Gtk.ResponseType.CANCEL) or True)
                    if e.state & Gdk.ModifierType.MOD1_MASK and e.keyval == Gdk.KEY_l
                    else False
                ),
            )
            scan()
        refresh()
        d.show_all()
        entry.grab_focus()
        if d.run() == Gtk.ResponseType.OK:
            model, it = view.get_selection().get_selected()
            if it is not None:
                i = model[it][1]
                uri = rows[i][0]
                idx = (
                    next((j for j, r in enumerate(self.items) if r[0] == uri), None)
                    if library
                    else i
                )
                if idx is None:
                    self.add_files([unquote(urlparse(uri).path)], True)
                else:
                    self.play(idx)
        if library:
            self.library_dialog = None
        d.destroy()

    def edit_tags(self):
        if not self.items:
            return
        from mutagen import File
        from mutagen.mp3 import MP3
        from mutagen.easyid3 import EasyID3

        errors = []
        for i in sorted(self.selected or {self.index}):
            uri = self.items[i][0]
            if not uri.startswith("file:"):
                errors.append(self.tr("Only local files can be edited"))
                continue
            path = Path(unquote(urlparse(uri).path))
            try:
                audio = (
                    MP3(path, ID3=EasyID3)
                    if path.suffix.lower() == ".mp3"
                    else File(path, easy=True)
                )
                if audio is None:
                    raise ValueError(path)
                if audio.tags is None:
                    audio.add_tags()
                d = self.dialog(self.tr("Edit tags"), self.tr("Save"))
                box = d.get_content_area()
                box.add(Gtk.Label(label=path.name))
                entries = {}
                for k, label in [
                    ("title", self.tr("Title")),
                    ("artist", self.tr("Artist")),
                    ("album", self.tr("Album")),
                    ("tracknumber", self.tr("Track number")),
                ]:
                    box.add(Gtk.Label(label=label, xalign=0))
                    v = audio.get(k, [""])[0]
                    entry = Gtk.Entry(text=v, width_chars=40)
                    box.add(entry)
                    entries[k] = (entry, v)
                d.show_all()
                if d.run() != Gtk.ResponseType.OK:
                    d.destroy()
                    break
                changes = {
                    k: e.get_text()
                    for k, (e, v) in entries.items()
                    if e.get_text() != v
                }
                d.destroy()
                if not changes:
                    continue
                for k, v in changes.items():
                    if v:
                        audio[k] = [v]
                    elif k in audio:
                        del audio[k]
                audio.save()
                if "title" in changes:
                    for row in self.items:
                        if row[0] == uri:
                            row[1] = changes["title"] or path.stem
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            self.info = " • ".join(errors)

    def preferences(self):
        d = self.dialog(self.tr("Preferences"))
        box = d.get_content_area()
        for label, key in [
            (self.tr("Equalizer"), "on"),
            (self.tr("Auto gain"), "auto"),
            (self.tr("Shuffle"), "shuffle"),
            (self.tr("Repeat playlist"), "repeat"),
        ]:
            b = Gtk.CheckButton(label=label)
            b.set_active(getattr(self, key))

            def changed(btn, k=key):
                setattr(self, k, btn.get_active())
                self.apply()
                if k == "shuffle":
                    self.played.clear()

            b.connect("toggled", changed)
            box.add(b)
        for label, key in [(self.tr("Volume"), "vol"), (self.tr("Balance"), "balance")]:
            box.add(Gtk.Label(label=label, xalign=0))
            slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            slider.set_value(getattr(self, key) * 100)

            def adjust(widget, k=key):
                setattr(self, k, widget.get_value() / 100)
                self.apply()

            slider.connect("value-changed", adjust)
            box.add(slider)
        for label, action in [
            (self.tr("Skins"), lambda: skins.manage(self)),
            (self.tr("Keyboard shortcuts"), self.shortcuts),
        ]:
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _, fn=action: fn())
            box.add(b)
        d.show_all()
        d.run()
        d.destroy()

    def shortcuts(self):
        d = self.dialog(self.tr("Keyboard shortcuts"))
        d.get_content_area().add(
            Gtk.Label(
                xalign=0,
                label=self.tr(
                    """Z / X / C / V / B    Previous · Restart · Pause · Stop · Next
Shift+V    Fade out and stop
← / →    Seek 5 seconds       ↑ / ↓    Volume
J / Ctrl+J    Jump to file / time
Alt+W / L / G    Roll up player / Library / Equalizer
Ctrl+P / F1    Preferences / About       Alt+3    Edit tags
Ctrl+L / Shift+L    YouTube or stream / Folder
Ctrl+N / O / S    New / Load / Save playlist
Ctrl+R / Ctrl+Shift+R    Reverse / Shuffle order
N / Tab    Toggle equalizer / Lower preamp
1–0 / Q–P    Raise / lower bands (classic skins)
Keypad 4 / 5 / 6    Previous / Play / Next
Keypad 7 / 9    Seek ±5 s       1 / 3    Skip ±10 tracks
Keypad 8 / 2    Volume       Space    Pause
Delete    Remove selection       F2    Shortcuts"""
                ),
            )
        )
        d.show_all()
        d.run()
        d.destroy()

    def key(self, w, e):
        key = Gdk.keyval_name(e.keyval) or ""
        m = Gdk.ModifierType
        mods = e.state & (m.CONTROL_MASK | m.MOD1_MASK | m.SHIFT_MASK)
        command = (
            ("ctrl+" if mods & m.CONTROL_MASK else "")
            + ("alt+" if mods & m.MOD1_MASK else "")
            + ("shift+" if mods & m.SHIFT_MASK else "")
            + key.lower()
        )
        if key.startswith("KP_") and not mods:
            n = {
                "End": "1",
                "Down": "2",
                "Page_Down": "3",
                "Next": "3",
                "Left": "4",
                "Begin": "5",
                "Right": "6",
                "Home": "7",
                "Page_Up": "9",
                "Prior": "9",
            }.get(key[3:], key[3:])
            command = {
                "1": "back10",
                "2": "down",
                "3": "forward10",
                "4": "z",
                "5": "x",
                "6": "b",
                "7": "left",
                "8": "up",
                "9": "right",
            }.get(n, "")

        def volume(delta):
            self.vol = round(max(0, min(1, self.vol + delta)), 3)
            self.apply()

        def gain(i, delta):
            self.gains[i] = max(-12, min(12, self.gains[i] + delta))
            self.apply()

        if self.skin and len(command) == 1:
            for keys, delta in [("1234567890", 1), ("qwertyuiop", -1)]:
                if command in keys:
                    gain(keys.index(command) + 1, delta)
                    return True
        actions = {
            "z": lambda: self.advance(-1),
            "x": lambda: self.play(self.index),
            "c": self.pause,
            "space": self.pause,
            "v": self.stop,
            "escape": self.stop,
            "shift+v": self.fade,
            "b": self.advance,
            "left": lambda: self.seek(self.pos - 5),
            "right": lambda: self.seek(self.pos + 5),
            "up": lambda: volume(0.05),
            "down": lambda: volume(-0.05),
            "j": self.search,
            "ctrl+j": self.timestamp,
            "alt+w": lambda: self.toggle_panel(0),
            "alt+l": lambda: self.search(True),
            "alt+g": lambda: self.toggle_panel(1),
            "ctrl+p": self.preferences,
            "f1": self.show_about,
            "f2": self.shortcuts,
            "alt+3": self.edit_tags,
            "ctrl+l": self.stream,
            "shift+l": lambda: self.choose("SELECT_FOLDER", start=True),
            "ctrl+n": self.new_queue,
            "ctrl+o": lambda: self.choose(replace=True),
            "ctrl+s": lambda: self.choose("SAVE"),
            "ctrl+shift+r": lambda: self.reorder(True),
            "ctrl+r": lambda: self.reorder(False),
            "n": self.toggle_eq,
            "tab": lambda: gain(0, -1),
            "back10": lambda: self.play(max(0, self.index - 10)),
            "forward10": lambda: self.play(min(len(self.items) - 1, self.index + 10)),
            "delete": self.remove,
            "o": self.choose,
            "l": self.choose,
        }
        fn = actions.get(command)
        if fn:
            fn()
            return True
        return False

    def toggle_eq(self):
        self.on = not self.on
        self.apply()
