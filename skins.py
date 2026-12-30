"""Read selected Winamp 2 bitmap resources directly from WSZ archives."""

import io, re, zipfile, hashlib, struct
from pathlib import Path, PurePosixPath
from gi.repository import Gdk, GdkPixbuf, Gtk
from session import directory, write

LIMIT = 16 * 1024 * 1024
NORD = "nord"


def library():
    return directory() / "skins"


class Skin:
    def __init__(self, data):
        if len(data) > LIMIT:
            raise ValueError("Archive exceeds 16 MiB")
        self.images = {}
        self.colors = {}
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 256 or sum(x.file_size for x in entries) > 32 * 1024**2:
                raise ValueError("Oversized archive")
            for item in entries:
                path = PurePosixPath(item.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or ":" in str(path):
                    raise ValueError("Unsafe path")
                name = path.name.lower()
                if name == "pledit.txt":
                    for k, v in re.findall(
                        r"(?im)^\s*(normalbg|normal|current|selectedbg)\s*=\s*#?([a-f0-9]{6})\b",
                        archive.read(item).decode("latin1"),
                    ):
                        self.colors[k.lower()] = "#" + v
                if name not in (
                    "main.bmp",
                    "eqmain.bmp",
                    "pledit.bmp",
                    "cbuttons.bmp",
                    "titlebar.bmp",
                    "posbar.bmp",
                    "volume.bmp",
                    "balance.bmp",
                    "numbers.bmp",
                ):
                    continue
                if name[:-4] in self.images:
                    continue
                raw = archive.read(item)
                if len(raw) < 26 or raw[:2] != b"BM":
                    raise ValueError(name)
                header = struct.unpack_from("<I", raw, 14)[0]
                width, height = struct.unpack_from(
                    "<HH" if header == 12 else "<ii", raw, 18
                )
                if not 0 < width <= 2048 or not 0 < abs(height) <= 2048:
                    raise ValueError(name)
                loader = GdkPixbuf.PixbufLoader.new_with_type("bmp")
                loader.write(raw)
                loader.close()
                image = loader.get_pixbuf()
                if image and image.get_width() > 1:
                    self.images[name[:-4]] = image
        if not self.fits("main", 275, 116):
            raise ValueError("Missing 275 × 116 main.bmp")

    def fits(self, name, w, h):
        p = self.images.get(name)
        return p is not None and p.get_width() >= w and p.get_height() >= h

    def paint(self, c, name, src, dst):
        sx, sy, sw, sh = src
        x, y, w, h = dst
        if not self.fits(name, sx + sw, sy + sh):
            return
        c.save()
        c.rectangle(x, y, w, h)
        c.clip()
        c.translate(x, y)
        c.scale(w / sw, h / sh)
        Gdk.cairo_set_source_pixbuf(c, self.images[name], -sx, -sy)
        c.paint()
        c.restore()

    def frame(self, c, i, y, h):
        if i == 2:
            for src, dst in [
                ((0, 0, 25, 20), (0, y, 45, 32)),
                ((26, 0, 25, 20), (45, y, 410, 32)),
                ((153, 0, 25, 20), (455, y, 45, 32)),
            ]:
                self.paint(c, "pledit", src, dst)
            if h > 26:
                self.paint(c, "pledit", (0, 72, 125, 38), (0, y + h - 62, 226, 62))
                self.paint(c, "pledit", (126, 72, 150, 38), (226, y + h - 62, 274, 62))
        else:
            self.paint(
                c,
                "eqmain" if i else "main",
                (0, 0, 275, 116 if h > 26 else 14),
                (0, y, 500, h),
            )
            if not i:
                self.paint(c, "titlebar", (27, 0, 275, 14), (0, y, 500, 26))


def activate(app, name):
    skin = None
    if name and name != NORD:
        if Path(name).name != name or not name.endswith(".wsz"):
            raise ValueError(name)
        with (library() / name).open("rb") as f:
            skin = Skin(f.read(LIMIT + 1))
    app.skin = skin
    app.skin_name = name


def install(app, path):
    with Path(path).open("rb") as f:
        data = f.read(LIMIT + 1)
    skin = Skin(data)
    name = Path(path).stem[:50] + "-" + hashlib.sha256(data).hexdigest()[:12] + ".wsz"
    write(library() / name, data)
    app.skin = skin
    app.skin_name = name


def manage(app):
    tr = app.tr
    dlg = Gtk.Dialog(title=tr("Skins"), transient_for=app, modal=True)
    dlg.set_border_width(12)
    box = dlg.get_content_area()
    box.set_spacing(10)
    combo = Gtk.ComboBoxText()
    box.pack_start(combo, False, False, 0)
    status = Gtk.Label()
    status.set_line_wrap(True)
    status.set_max_width_chars(50)
    remove_button = Gtk.Button(label=tr("Remove skin"))

    def refresh():
        combo.remove_all()
        combo.append(NORD, "Nord")
        combo.append("classic", tr("PhosphorDeck Classic"))
        for p in sorted(library().glob("*.wsz")):
            combo.append(p.name, p.stem[:-13] or p.stem)
        combo.set_active_id(app.skin_name or "classic")
        remove_button.set_sensitive(app.skin is not None)

    def select(_):
        key = combo.get_active_id()
        remove_button.set_sensitive(bool(key and key.endswith(".wsz")))
        if not key:
            return
        try:
            activate(app, "" if key == "classic" else key)
            status.set_text("")
        except Exception as e:
            status.set_text(tr("Invalid skin") + " " + str(e))

    def browse(_):
        chooser = Gtk.FileChooserDialog(
            title=tr("Import skin…"),
            transient_for=dlg,
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_buttons(
            tr("Cancel"), Gtk.ResponseType.CANCEL, tr("Add"), Gtk.ResponseType.OK
        )
        filt = Gtk.FileFilter()
        filt.set_name("Winamp Classic (*.wsz, *.zip)")
        for ext in ("*.wsz", "*.WSZ", "*.zip", "*.ZIP"):
            filt.add_pattern(ext)
        chooser.add_filter(filt)
        if chooser.run() == Gtk.ResponseType.OK:
            try:
                install(app, chooser.get_filename())
                refresh()
            except Exception as e:
                status.set_text(tr("Invalid skin") + " " + str(e))
        chooser.destroy()

    def remove(_):
        key = combo.get_active_id()
        if key and key.endswith(".wsz"):
            try:
                (library() / key).unlink()
                activate(app, NORD)
                refresh()
            except OSError as e:
                status.set_text(str(e))

    refresh()
    combo.connect("changed", select)
    import_button = Gtk.Button(label=tr("Import skin…"))
    import_button.connect("clicked", browse)
    remove_button.connect("clicked", remove)
    box.pack_start(import_button, False, False, 0)
    box.pack_start(remove_button, False, False, 0)
    box.pack_start(status, False, False, 0)
    dlg.add_button(tr("Close"), Gtk.ResponseType.CLOSE)
    dlg.show_all()
    dlg.run()
    dlg.destroy()
