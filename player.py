#!/usr/bin/python3
import gi, sys, random, math, time, cairo, threading
from pathlib import Path
from urllib.parse import unquote, urlparse
import playlists, youtube

for lib, v in [("Gtk", "3.0"), ("Gst", "1.0"), ("GstPbutils", "1.0")]:
    gi.require_version(lib, v)
from gi.repository import Gtk, Gdk, GdkPixbuf, Gst, GstPbutils, GLib

import gettext
import skins, session
from controls import Commands


def N_(message):
    """Mark dynamic labels for gettext extraction before rendering."""
    return message


Gst.init(None)
S = Gst.State
F = [70, 180, 320, 600, 1000, 3000, 6000, 12000, 14000, 16000]
presets = {
    N_("Flat"): [0] * 10,
    N_("Rock"): [5, 3, -2, -3, -1, 2, 4, 5, 5, 4],
    N_("Bass"): [7, 5, 3, 1, 0, 0, 0, 0, 0, 0],
    N_("Voice"): [-4, -2, 1, 3, 4, 4, 2, 0, -2, -3],
}


def stamp(t):
    return f"{int(t)//60:02}:{int(t)%60:02}"


def clamp(v):
    return min(1, max(0, v))


green = "#40ff43"
black = "#030607"
gold = "#e4bb62"
white = "#f7fbff"
ink = "#182032"

# Nord equivalents for the native readouts, indicators, and controls.
NORD_COLORS = {
    green: "#88c0d0",  # Frost, active readouts
    black: "#2e3440",  # Polar Night, recessed displays
    gold: "#ebcb8b",  # Aurora, secondary accents
    white: "#eceff4",  # Snow Storm, labels
    ink: "#2e3440",
    "#859098": "#d8dee9",  # Status labels
    "#07250d": "#434c5e",  # Unlit digits
    "#efdf32": "#81a1c1",  # Spectrum mids
    "#ff7820": "#ebcb8b",  # Spectrum peaks
    "#9096a5": "#d8dee9",  # Inactive channel label
    "#ff8521": "#88c0d0",  # Volume
    "#4e5869": "#88c0d0",  # Seek progress
    "#24322d": "#4c566a",  # EQ grid
    "#fada20": "#81a1c1",  # EQ fader tracks
    "#263f70": "#434c5e",  # Playlist selection
    "#9caac0": "#81a1c1",  # Playlist resize grip
}


class Player(Gtk.Window, Commands):
    def __init__(self, persistent=True):
        super().__init__(title="PhosphorDeck")
        self.tr = gettext.translation(
            "phosphordeck",
            localedir=Path(__file__).resolve().parent / "locale",
            fallback=True,
        ).gettext
        self.skin = None
        self.skin_name = skins.NORD
        self.folders = []
        self.controls = None
        self.fade_timer = None
        self.set_decorated(False)
        self.set_resizable(False)
        branding = Path(__file__).resolve().parent / "branding"
        self.logo_path = str(branding / "logo.svg")
        self.tray_icon_path = str(branding / "tray-small.svg")
        window_icon = GdkPixbuf.Pixbuf.new_from_file_at_size(
            self.tray_icon_path, 32, 32
        )
        self.badge = None
        self.playlist_rows = 7
        self.resize_cursor = Gdk.Cursor.new_from_name(self.get_display(), "ns-resize")
        self.fold = [False] * 3
        self.visible_panels = [1] * 3
        self.floating = set()
        self.moving = None
        self.wayland = "Wayland" in type(self.get_display()).__name__
        self.windows = [
            self,
            Gtk.Window(title=self.tr("PhosphorDeck — Equalizer")),
            Gtk.Window(title=self.tr("PhosphorDeck — Playlist")),
        ]
        self.views = []
        self.targets = [
            Gtk.TargetEntry.new(
                "application/x-phosphordeck-panel", Gtk.TargetFlags.SAME_APP, 0
            )
        ]
        for i, win in enumerate(self.windows):
            win.set_icon(window_icon)
            win.set_decorated(False)
            win.set_resizable(False)
            view = Gtk.DrawingArea()
            view.panel_id = i
            view.hits = []
            self.views.append(view)
            win.add(view)
            view.connect("draw", self.draw)
            view.add_events(Gdk.EventMask.ALL_EVENTS_MASK)
            for signal in (
                "button-press-event",
                "button-release-event",
                "motion-notify-event",
                "scroll-event",
            ):
                view.connect(signal, self.event_handler)
            win.connect("key-press-event", self.key)
            if i:
                win.connect("delete-event", self.hide_panel, i)
            if self.wayland:
                view.connect("drag-failed", self.drag_failed)
                view.connect("drag-end", self.drag_end)
        self.canvas = self.views[0]
        if self.wayland:
            self.canvas.drag_dest_set(
                Gtk.DestDefaults.MOTION, self.targets, Gdk.DragAction.MOVE
            )
            self.canvas.connect("drag-drop", self.drop_panel)
        self.layout()
        self.connect("destroy", self.shutdown)
        self.items = []
        self.index = 0
        self.offset = 0
        self.selected = set()
        self.hits = []
        self.drag = None
        self.vol = 0.65
        self.balance = 0.5
        self.gains = [0] * 11
        self.on = True
        self.auto = True
        self.shuffle = False
        self.played = set()
        self.repeat = False
        self.player = Gst.ElementFactory.make("playbin")
        self.youtube = youtube.Resolver(self)
        self.player.connect("source-setup", self.youtube.source)
        self.player.props.flags = 2 | 16
        self.fx = Gst.parse_bin_from_description(
            "audioconvert ! audio/x-raw,format=F32LE ! volume name=pre ! equalizer-nbands name=eq num-bands=10 ! audioconvert ! audiopanorama name=pan method=simple ! spectrum name=spec bands=40 interval=50000000 threshold=-75 ! audioconvert",
            True,
        )
        self.player.props.audio_filter = self.fx
        self.bands = [
            self.fx.get_by_name("eq").get_child_by_index(i) for i in range(10)
        ]
        for b, f in zip(self.bands, F):
            b.props.freq = f
            b.props.bandwidth = f * (0.18 if f >= 12000 else 0.65)
        self.session = session.Session(self) if persistent else None
        self.layout()
        self.apply()
        bus = self.player.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self.message)
        self.stop()
        try:
            skins.activate(self, self.skin_name)
        except Exception:
            skins.activate(self, skins.NORD)
            self.info = self.tr("Invalid skin")
        self.save_timer = (
            GLib.timeout_add_seconds(3, self.session.save) if self.session else None
        )
        self.tick_timer = GLib.timeout_add(50, self.tick)
        if persistent:
            try:
                from desktop import Controls

                self.controls = Controls(self)
            except Exception as e:
                print("MPRIS:", e, file=sys.stderr)

    def shutdown(self, *args):
        GLib.source_remove(self.tick_timer)
        if self.controls:
            self.controls.close()
        if self.session:
            GLib.source_remove(self.save_timer)
            self.session.save()
        self.stop()
        for win in self.windows[1:]:
            win.destroy()
        if Gtk.main_level():
            Gtk.main_quit()

    def hide_panel(self, win, event, i):
        self.visible_panels[i] = 0
        self.layout()
        return True

    def panel_height(self, i):
        return 26 if self.fold[i] else (210, 208, 101 + 21 * self.playlist_rows)[i]

    def resize_playlist(self, rows):
        rows = min(100, max(3, rows))
        if rows != self.playlist_rows:
            self.playlist_rows = rows
            self.offset = min(self.offset, max(0, len(self.items) - rows))
            self.layout()

    def layout(self):
        self.height = sum(
            self.panel_height(i)
            for i in range(3)
            if self.visible_panels[i] and i not in self.floating
        )
        for i, (win, view) in enumerate(zip(self.windows, self.views)):
            if i and (i not in self.floating or not self.visible_panels[i]):
                win.hide()
                continue
            h = self.panel_height(i) if i else self.height
            view.set_size_request(500, h)
            win.resize(500, h)
            if i:
                win.show_all()
            view.queue_draw()

    def dock(self, i):
        self.floating.discard(i)
        self.moving = None
        self.layout()
        self.present()

    def undock(self, i):
        self.floating.add(i)
        self.layout()

    def near_edge(self, x, y, tolerance):
        return -tolerance <= x <= 500 + tolerance and any(
            abs(y - edge) <= tolerance for edge in (self.panel_height(0), self.height)
        )

    def move_panel(self, w, e, release=False):
        i, start_x, start_y, dx, dy = self.moving
        if not self.started:
            if release:
                self.moving = None
                return
            if max(abs(e.x_root - start_x), abs(e.y_root - start_y)) < 7:
                return
            self.started = True
            if self.wayland:
                # Let the compositor carry a panel preview between native surfaces.
                context = w.drag_begin_with_coordinates(
                    Gtk.TargetList.new(self.targets), Gdk.DragAction.MOVE, 1, e, -1, -1
                )
                image = Gdk.pixbuf_get_from_window(
                    w.get_window(), 0, self.source_top, 500, self.panel_height(i)
                )
                if image:
                    Gtk.drag_set_icon_pixbuf(context, image, dx, dy)
                return
            if i not in self.floating:
                self.undock(i)
        if self.wayland:
            return
        x, y = int(e.x_root) - dx, int(e.y_root) - dy
        self.windows[i].move(x, y)
        if release:
            self.moving = None
            _, mx, my = self.canvas.get_window().get_origin()
            if self.near_edge(x + 250 - mx, y - my, 36):
                self.dock(i)

    def drop_panel(self, w, context, x, y, timestamp):
        if not self.moving or Gtk.drag_get_source_widget(context) not in self.views:
            return False
        i = self.moving[0]
        Gtk.drag_finish(context, True, False, timestamp)
        if self.near_edge(x, y, 48):
            self.dock(i)
        else:
            self.undock(i)
        return True

    def drag_failed(self, w, context, result):
        if self.moving and result in (Gtk.DragResult.NO_TARGET, Gtk.DragResult.ERROR):
            self.undock(self.moving[0])
        return True

    def drag_end(self, *args):
        self.moving = None

    def apply(self):
        self.player.props.volume = self.vol
        self.fx.get_by_name("pan").props.panorama = self.balance * 2 - 1
        gain = self.gains[0] if self.on else 0
        if self.auto and self.on:
            gain -= max(0, max(self.gains[1:]))
        self.fx.get_by_name("pre").props.volume = 10 ** (gain / 20)
        for b, g in zip(self.bands, self.gains[1:]):
            b.props.gain = g if self.on else 0

    @property
    def current_track(self):
        return self.intro or (self.items[self.index] if self.items else None)

    def first_launch(self, explicit_media=False):
        if not self.session:
            return
        folder = self.session.path.parent
        pending = folder / "intro-pending"
        fresh = not self.session.path.exists() or pending.exists()
        if pending.exists():
            old = (
                Path.home() / "Desktop" / "winamp-it-really-whips-the-llamas-ass.mp3"
            ).as_uri()
            if len(self.items) == 1 and self.items[0][0] == old:
                self.new_queue()
                self.session.save()
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            (folder / "intro-played").touch(mode=0o600, exist_ok=False)
            pending.unlink(missing_ok=True)
        except FileExistsError:
            return
        except OSError as exc:
            self.info = str(exc)
            return
        if fresh and not explicit_media and not self.items:
            path = Path(__file__).resolve().parent / "audio" / "The_Alpaca_Protocol.mp3"
            if path.is_file():
                self.intro = [path.as_uri(), "The Alpaca Protocol", 0]
                self.start_audio(self.intro[0])

    def stop(self):
        self.intro = None
        self.youtube.cancel()
        self.cancel_fade()
        self.player.set_state(S.NULL)
        self.state = S.NULL
        self.pos = 0
        self.level = [-75] * 40
        self.info = ""
        self.rate = self.kbps = self.channels = 0

    def play(self, i=None):
        if self.intro and i is None:
            return self.start_audio()
        if not self.items:
            return self.choose()
        if i is not None or self.state == S.NULL:
            self.stop()
            if i is not None:
                self.index = i % len(self.items)
            self.offset = min(max(self.index - self.playlist_rows // 2, 0), max(0, len(self.items) - self.playlist_rows))
            row = self.items[self.index]
            if youtube.is_youtube(row[0]):
                self.youtube_retry = True
                return self.youtube.resolve(row)
            return self.start_audio(row[0])
        self.start_audio()

    def start_audio(self, uri=None):
        if uri:
            self.player.props.uri = uri
        self.state = S.PLAYING
        self.player.set_state(self.state)

    def pause(self):
        self.cancel_fade()
        if self.state == S.PLAYING:
            self.state = S.PAUSED
            self.player.set_state(self.state)
        else:
            self.play()

    def advance(self, d=1):
        if self.shuffle and len(self.items) > 1 and d > 0:
            self.played.add(self.index)
            remaining = set(range(len(self.items))) - self.played
            if not remaining:
                self.played = {self.index}
                remaining = set(range(len(self.items))) - self.played
            return self.play(random.choice(sorted(remaining)))
        self.play(self.index + d)

    def message(self, b, m):
        T = Gst.MessageType
        if m.type == T.ERROR:
            error = m.parse_error()[0]
            retry = (
                self.youtube.agent
                and self.pos == 0
                and self.youtube_retry
                and self.items
            )
            self.stop()
            if retry:
                self.youtube_retry = False
                return self.youtube.resolve(self.items[self.index])
            self.info = error.message
        elif m.type == T.EOS:
            if self.intro:
                return self.stop()
            more = (
                len(self.played | {self.index}) < len(self.items)
                if self.shuffle
                else self.index + 1 < len(self.items)
            )
            if self.repeat or more:
                self.advance()
            else:
                self.stop()
        elif (
            m.type == T.ELEMENT
            and m.get_structure()
            and m.get_structure().get_name() == "spectrum"
        ):
            s = m.get_structure()
            try:
                self.level = list(s.get_value("magnitude"))
            except TypeError:
                values = s.to_string().split("magnitude=(float){")[-1].split("}")[0]
                self.level = [float(v) for v in values.split(",")]
        elif m.type == T.TAG:
            tags = m.parse_tag()
            for k in ["bitrate", "nominal-bitrate"]:
                ok, v = tags.get_uint(k)
                if ok:
                    self.kbps = round(v / 1000)

    def tick(self):
        if self.state == S.PLAYING:
            for query, key in [
                (self.player.query_position, "pos"),
                (self.player.query_duration, "length"),
            ]:
                ok, v = query(Gst.Format.TIME)
                if ok and v >= 0:
                    if key == "pos":
                        self.pos = v / Gst.SECOND
                    else:
                        self.current_track[2] = v / Gst.SECOND
            caps = self.fx.get_static_pad("sink").get_current_caps()
            if caps:
                s = caps.get_structure(0)
                self.rate = s.get_value("rate") / 1000
                self.channels = s.get_value("channels")
        for view in self.views:
            if view.get_mapped():
                view.queue_draw()
        return True

    def add_files(self, paths, start=False, replace=False):
        first = len(self.items)
        new = []
        for p in paths:
            try:
                if Path(p).suffix.lower() == ".wsz":
                    skins.install(self, p)
                    continue
                for u in playlists.entries(p):
                    new.append([u, Path(unquote(urlparse(u).path)).stem or u, 0])
            except Exception as e:
                self.info = str(e)
        if replace and new:
            self.new_queue()
            first = 0
        self.items.extend(new)

        def scan():
            d = GstPbutils.Discoverer.new(4 * Gst.SECOND)
            for row in new:
                if not row[0].startswith("file:"):
                    continue
                try:
                    a = d.discover_uri(row[0])
                    dur = a.get_duration()
                    if dur != Gst.CLOCK_TIME_NONE:
                        row[2] = dur / Gst.SECOND
                    tags = a.get_tags()
                    if tags and tags.get_string("title")[0]:
                        row[1] = tags.get_string("title")[1]
                except GLib.Error:
                    pass

        threading.Thread(target=scan, daemon=True).start()
        if start and new:
            self.play(first)

    def choose(self, mode="OPEN", start=False, replace=False):
        dlg = Gtk.FileChooserDialog(
            title=(
                self.tr("Save playlist (.m3u8, .pls, .xspf)")
                if mode == "SAVE"
                else self.tr("Add music or playlists")
            ),
            transient_for=self,
            action=getattr(Gtk.FileChooserAction, mode),
        )
        dlg.add_buttons(
            self.tr("Cancel"),
            Gtk.ResponseType.CANCEL,
            self.tr("Save") if mode == "SAVE" else self.tr("Add"),
            Gtk.ResponseType.OK,
        )
        if mode == "SAVE":
            dlg.set_current_name("Playlist.m3u8")
            dlg.set_do_overwrite_confirmation(True)
        elif mode == "OPEN":
            dlg.set_select_multiple(True)
        if dlg.run() == Gtk.ResponseType.OK:
            if mode == "SAVE":
                try:
                    playlists.save(dlg.get_filename(), [r[0] for r in self.items])
                except OSError as e:
                    self.info = str(e)
            else:
                self.add_files(
                    dlg.get_filenames(), start or replace or not self.items, replace
                )
        dlg.destroy()

    def remove(self):
        self.played.clear()
        if not self.items:
            return
        ids = self.selected or {self.index}
        if self.index in ids:
            self.stop()
        self.items = [r for i, r in enumerate(self.items) if i not in ids]
        self.index = max(
            0, min(len(self.items) - 1, self.index - sum(i < self.index for i in ids))
        )
        self.selected = set()
        self.offset = 0

    def show_about(self):
        dialog = Gtk.AboutDialog(
            transient_for=self, modal=True, destroy_with_parent=True
        )
        dialog.set_program_name("PhosphorDeck")
        logo = GdkPixbuf.Pixbuf.new_from_file_at_size(self.logo_path, 294, 54)
        background = GdkPixbuf.Pixbuf.new(
            GdkPixbuf.Colorspace.RGB, False, 8,
            logo.get_width() + 24, logo.get_height() + 16,
        )
        background.fill(0x2E3440FF)
        logo.composite(
            background, 12, 8, logo.get_width(), logo.get_height(), 12, 8,
            1, 1, GdkPixbuf.InterpType.NEAREST, 255,
        )
        dialog.set_logo(background)
        dialog.set_comments(
            self.tr(
                "A retro hi-fi music player for Linux with a live spectrum analyzer, "
                "ten-band equalizer and detachable playlist.\n\n"
                "Built with GTK 3 and GStreamer for X11 and Wayland."
            )
        )
        dialog.connect("response", lambda window, response: window.destroy())
        dialog.show()

    def menu(self, choices):
        self.popup = Gtk.Menu()
        for label, action in choices.items():
            item = Gtk.MenuItem(label=self.tr(label))
            item.connect("activate", lambda _, fn=action: fn())
            self.popup.append(item)
        self.popup.show_all()
        self.popup.popup_at_pointer(None)

    def event_handler(self, w, e):
        if e.type == Gdk.EventType.BUTTON_RELEASE:
            self.drag = None
            if self.moving and not (self.wayland and self.started):
                self.move_panel(w, e, True)
        elif e.type == Gdk.EventType.SCROLL:
            d = -1 if e.direction == Gdk.ScrollDirection.UP or e.delta_y < 0 else 1
            self.offset = max(0, min(len(self.items) - self.playlist_rows, self.offset + d))
        elif e.type == Gdk.EventType.MOTION_NOTIFY:
            if self.moving:
                if not (self.wayland and self.started):
                    self.move_panel(w, e)
            elif self.drag:
                self.drag(e.x, e.y)
            else:
                on_grip = getattr(w, "grip_top", None)
                cursor = self.resize_cursor if on_grip is not None and e.y >= on_grip else None
                if getattr(w, "resize_hover", None) != cursor:
                    w.get_window().set_cursor(cursor)
                    w.resize_hover = cursor
        elif e.type in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.DOUBLE_BUTTON_PRESS):
            for x, y, a, b, fn, drag in reversed(w.hits):
                if x <= e.x < x + a and y <= e.y < y + b:
                    if isinstance(fn, tuple):
                        i = fn[0]
                        if e.button != 1:
                            break
                        if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS and i:
                            self.moving = None
                            if i in self.floating:
                                self.dock(i)
                            else:
                                self.undock(i)
                        elif not i or (
                            w.panel_id and e.state & Gdk.ModifierType.SHIFT_MASK
                        ):
                            w.get_toplevel().begin_move_drag(
                                1, int(e.x_root), int(e.y_root), e.time
                            )
                        else:
                            self.source_top = y
                            self.started = False
                            self.moving = (
                                i,
                                e.x_root,
                                e.y_root,
                                int(e.x),
                                int(e.y - y),
                            )
                    elif drag:
                        self.drag = fn
                        fn(e.x, e.y)
                    elif isinstance(fn, int):
                        if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                            self.play(fn)
                        elif e.state & Gdk.ModifierType.CONTROL_MASK:
                            self.selected.symmetric_difference_update({fn})
                        else:
                            self.selected = {fn}
                    elif fn:
                        if e.type == Gdk.EventType.BUTTON_PRESS:
                            fn()
                    break

    def draw(self, w, c):
        host = getattr(w, "panel_id", 0)
        hits = []
        if not host:
            self.hits = hits
        if w is not None:
            w.hits = hits
            w.grip_top = None

        nord = self.skin_name == skins.NORD
        colors = NORD_COLORS if nord else {}

        def rgb(col):
            col = colors.get(col, col)
            return tuple(x / 255 for x in bytes.fromhex(col[1:]))

        def box(x, y, a, b, color):
            if isinstance(color, tuple):
                g = cairo.LinearGradient(0, y, 0, y + b)
                for i, k in enumerate(color):
                    g.add_color_stop_rgb(i / (len(color) - 1), *rgb(k))
                c.set_source(g)
            else:
                c.set_source_rgb(*rgb(color))
            c.rectangle(x, y, a, b)
            c.fill()

        def bevel(x, y, a, b, col, hi="#f6fdff", lo="#30384a"):
            if nord:
                box(x, y, a, b, "#4c566a")
                box(x + 1, y + 1, a - 2, b - 2, col)
                return
            box(x, y, a, b, "#090d16")
            box(x + 1, y + 1, a - 2, b - 2, hi)
            box(x + 2, y + 2, a - 3, b - 3, lo)
            box(x + 3, y + 3, a - 6, b - 6, col)

        def lcd(x, y, a, b):
            bevel(x, y, a, b, black, "#101424", "#8793a8")

        # Transport symbols use a 16-unit grid so they work without symbol fonts.
        icons = ("|◀", "▶", "Ⅱ", "■", "▶|", "⏏")

        def symbol(label, cx, cy, size, color):
            c.save()
            c.new_path()
            c.translate(round(cx), round(cy))
            c.scale(size / 16, size / 16)
            c.set_source_rgb(*rgb(color))
            if label in ("▶", "|◀", "▶|"):
                if label == "|◀":
                    c.scale(-1, 1)
                if label != "▶":
                    c.rectangle(5, -7, 3, 14)
                    c.translate(-2, 0)
                c.move_to(-5, -7)
                c.line_to(6, 0)
                c.line_to(-5, 7)
            elif label == "Ⅱ":
                for x in (-6, 2):
                    c.rectangle(x, -7, 4, 14)
            elif label == "■":
                c.rectangle(-6, -6, 12, 12)
            elif label == "⏏":
                c.rectangle(-7, 4, 14, 3)
                c.move_to(-8, 2)
                c.line_to(0, -7)
                c.line_to(8, 2)
            elif label == "↻":
                c.set_line_width(2.4)
                c.arc(0, 0, 5.6, -0.25, 5.42)
                c.stroke()
                c.move_to(0, -3)
                c.line_to(5, -2)
                c.line_to(5, -8)
            elif label == "≡":
                for y in (-5, -1, 3):
                    c.rectangle(-6, y, 12, 2)
            elif label == "□":
                c.set_line_width(2)
                c.rectangle(-6, -5, 12, 10)
                c.stroke()
            elif label == "−":
                c.rectangle(-6, 2, 12, 2)
            elif label == "×":
                c.set_line_width(2.5)
                for sign in (-1, 1):
                    c.move_to(-5, sign * 5)
                    c.line_to(5, -sign * 5)
                c.stroke()
            c.fill()
            c.restore()

        def text(x, y, t, size=12, color=white, center=False, mono=False):
            c.select_font_face("monospace" if mono else "sans-serif", 0, 1)
            c.set_font_size(size)
            c.set_source_rgb(*rgb(color))
            c.move_to(round(x - c.text_extents(t)[4] / 2) if center else x, y)
            c.show_text(t)

        def hit(x, y, a, b, fn, drag=False):
            hits.append((x, y, a, b, fn, drag))

        silver = "#d8dee9" if nord else ("#e8eff6", "#b7c3d0", "#98a7bb", "#c3cfde")
        bronze = "#88c0d0" if nord else ("#ffe29b", "#c08a41", "#92622a", "#f4c878")
        button_ink = white if nord else ink

        def button(x, y, a, b, label, fn, led=None, size=11):
            bevel(x, y, a, b, "#3b4252" if nord else silver)
            if led is not None:
                box(x + 5, y + b // 2 - 3, 7, 7, ink)
                box(
                    x + 6, y + b // 2 - 2, 5, 5,
                    green if led else "#4c566a" if nord else "#364532",
                )
            cx, cy = x + a / 2 + (5 if led is not None else 0), y + b / 2
            if label in icons or label in ("≡", "□", "−", "×", "↻"):
                symbol(label, cx, cy, size, button_ink)
            else:
                label = self.tr(label)
                c.select_font_face("sans-serif", 0, 1)
                c.set_font_size(size)
                available = a - (19 if led is not None else 8)
                width = c.text_extents(label)[2]
                if width > available:
                    c.set_font_size(size * available / width)
                left, top, width, height, _, _ = c.text_extents(label)
                c.set_source_rgb(*rgb(button_ink))
                c.move_to(round(cx - width / 2 - left), round(cy - height / 2 - top))
                c.show_text(label)
            hit(x, y, a, b, fn)

        def toggle(key):
            if key == "shuffle":
                self.played.clear()
            setattr(self, key, not getattr(self, key))
            self.apply()

        def panel(i):
            self.visible_panels[i] ^= 1
            self.layout()

        def fold(i):
            self.fold[i] = not self.fold[i]
            self.layout()

        opts = {
            N_("Add files…"): self.choose,
            N_("Add folder…"): lambda: self.choose("SELECT_FOLDER"),
            N_("Save playlist…"): lambda: self.choose("SAVE"),
            N_("Equalizer"): lambda: panel(1),
            N_("Playlist"): lambda: panel(2),
            N_("New playlist"): self.new_queue,
            N_("Load playlist…"): lambda: self.choose(replace=True),
            N_("Media library"): lambda: self.search(True),
            N_("Open YouTube playlist, video or stream URL"): self.stream,
            N_("Edit tags"): self.edit_tags,
            N_("Skins"): lambda: skins.manage(self),
            N_("Preferences"): self.preferences,
            N_("Keyboard shortcuts"): self.shortcuts,
            N_("About PhosphorDeck"): self.show_about,
            N_("Quit"): self.close,
        }

        def frame(i, y, h, title):
            h = 26 if self.fold[i] else h
            bevel(
                0,
                y,
                500,
                h,
                "#2e3440" if nord else ("#566282", "#333d5b", "#27314c", "#424e69"),
                "#98abc4",
                "#111626",
            )
            if self.skin:
                self.skin.frame(c, i, y, h)
            hit(3, y, 494, 24, (i,))
            custom_title = self.skin and (
                (i == 0 and self.skin.fits("titlebar", 302, 14))
                or (i == 1 and self.skin.fits("eqmain", 275, 116))
            )
            if nord:
                box(1, y + 1, 498, 24, "#3b4252")
                box(32, y + 13, 105, 1, "#5e81ac")
                box(333, y + 13, 96, 1, "#5e81ac")
            elif not custom_title:
                for x in (32, 333):
                    for k in (9, 13, 17):
                        box(x, y + k, 105, 2, ("#ffe299", "#97662d"))
            if not custom_title:
                text(236, y + 18, self.tr(title), 13, white, True)
            button(6, y + 5, 19, 16, "≡", lambda: self.menu(opts), size=13)
            button(434, y + 5, 19, 16, "−", self.windows[host].iconify)
            button(454, y + 5, 19, 16, "□", lambda: fold(i))
            button(
                474,
                y + 5,
                19,
                16,
                "×",
                (lambda: panel(i)) if i else self.close,
                size=13,
            )
            return y + h

        current = self.current_track or ["", self.tr("PHOSPHORDECK  •  ADD MUSIC"), 0]
        length = current[2]
        actions = [
            lambda: self.advance(-1),
            self.play,
            self.pause,
            self.stop,
            self.advance,
            self.choose,
        ]
        y = 0 if host else frame(0, 0, 210, "PHOSPHORDECK")
        if not host and not self.fold[0]:
            lcd(12, 30, 182, 104)
            for i, t in enumerate("OAIDV"):
                text(20, 49 + i * 18, t, 10, "#859098")
            status = "▶" if self.state == S.PLAYING else "Ⅱ" if self.state == S.PAUSED else "■"
            symbol(status, 41, 62, 12, green)
            for i, t in enumerate(stamp(self.pos)[-5:]):
                x = 55 + i * 27
                if self.skin and t.isdigit() and self.skin.fits("numbers", 90, 13):
                    self.skin.paint(
                        c, "numbers", (int(t) * 9, 0, 9, 13), (x, 41, 22, 40)
                    )
                    continue
                if t == ":":
                    for j in (54, 69):
                        box(x + 8, j, 5, 5, green)
                else:
                    for j, (dx, dy, a, b) in enumerate(
                        [
                            (2, 0, 16, 4),
                            (18, 2, 4, 16),
                            (18, 22, 4, 16),
                            (2, 36, 16, 4),
                            (0, 22, 4, 16),
                            (0, 2, 4, 16),
                            (2, 18, 16, 4),
                        ]
                    ):
                        box(
                            x + dx,
                            41 + dy,
                            a,
                            b,
                            (
                                green
                                if str(j)
                                in [
                                    "012345",
                                    "12",
                                    "01643",
                                    "01623",
                                    "5612",
                                    "05623",
                                    "056234",
                                    "012",
                                    "0123456",
                                    "012356",
                                ][int(t)]
                                else "#07250d"
                            ),
                        )
            for i, v in enumerate(self.level[:40]):
                for j in range(1 + int(clamp((v + 75) / 70) * 12)):
                    box(
                        31 + i * 4,
                        125 - j * 3,
                        3,
                        2,
                        green if j < 7 else "#efdf32" if j < 10 else "#ff7820",
                    )
            lcd(202, 30, 286, 34)
            msg = self.info or current[1] + ("  " + stamp(length) if length else "")
            if len(msg) > 30:
                msg += "   •   "
                n = int(time.monotonic() * 5) % len(msg)
                msg = (msg * 2)[n : n + 30]
            text(210, 52, msg, 14, green, False, True)
            for x, val, unit in [(202, self.kbps, "kbps"), (295, self.rate, "kHz")]:
                lcd(x, 69, 50, 24)
                text(x + 25, 86, f"{val:g}" if val else "---", 13, green, True, True)
                text(x + 53, 85, unit)
            for i, t in enumerate([self.tr("mono"), self.tr("stereo")]):
                text(
                    382 + i * 48,
                    85,
                    t,
                    12,
                    green if self.channels == i + 1 else "#9096a5",
                )

            def slider(x, y, a, key, v, color):
                lcd(x, y, a, 15)
                p = round((a - 26) * v)
                box(x + 4, y + 5, p + 8, 5, color)
                bevel(x + p, y - 3, 26, 21, bronze if key == "seek" else silver)
                for j in (9, 13, 17):
                    box(x + p + j, y + 2, 1, 11, ink)

                if self.skin:
                    if key == "seek":
                        self.skin.paint(c, "posbar", (0, 0, 248, 10), (x, y, a, 15))
                        if self.skin.fits("posbar", 278, 10):
                            self.skin.paint(
                                c, "posbar", (248, 0, 29, 10), (x + p, y - 3, 26, 21)
                            )
                        elif self.skin.fits("posbar", 248, 10):
                            bevel(x + p, y - 3, 26, 21, bronze)
                    else:
                        name = "volume" if key == "vol" else "balance"
                        frame = round(27 * (v if key == "vol" else abs(2 * v - 1)))
                        self.skin.paint(
                            c,
                            name,
                            (0, frame * 15, 68 if key == "vol" else 38, 13),
                            (x, y, a, 15),
                        )
                        self.skin.paint(
                            c, name, (15, 422, 14, 11), (x + p, y - 3, 26, 21)
                        )

                def move(mx, my):
                    f = clamp((mx - x - 13) / (a - 26))
                    if key == "seek":
                        self.seek(length * f)
                    else:
                        setattr(self, key, f)
                        self.apply()

                hit(x, y - 4, a, 24, move, True)

            slider(202, 109, 109, "vol", self.vol, "#ff8521")
            slider(318, 109, 73, "balance", self.balance, green)
            for i, t in enumerate([N_("EQ"), N_("PL")]):
                button(
                    396 + 47 * i,
                    104,
                    45,
                    25,
                    t,
                    lambda i=i: panel(i + 1),
                    self.visible_panels[i + 1],
                )
            slider(12, 142, 476, "seek", clamp(self.pos / (length or 1)), "#4e5869")
            for i, fn in enumerate(actions):
                button(
                    12 + i * 42 + (10 if i == 5 else 0),
                    166,
                    42,
                    34,
                    icons[i],
                    fn,
                    size=17,
                )
                if self.skin:
                    self.skin.paint(
                        c,
                        "cbuttons",
                        (
                            [0, 23, 46, 69, 92, 114][i],
                            0,
                            23 if i < 4 else 22,
                            18 if i == 5 else 16,
                        ),
                        (12 + i * 42 + (10 if i == 5 else 0), 166, 42, 34),
                    )
            button(
                286, 170, 93, 27, N_("SHUFFLE"), lambda: toggle("shuffle"), self.shuffle
            )
            button(380, 170, 59, 27, "↻", lambda: toggle("repeat"), self.repeat, 19)
            scale = self.canvas.get_scale_factor()
            size = 36 * scale
            if self.badge is None or self.badge.get_width() != size:
                self.badge = GdkPixbuf.Pixbuf.new_from_file_at_size(
                    self.tray_icon_path, size, size
                )
            c.save()
            c.translate(447, 165)
            c.scale(1 / scale, 1 / scale)
            Gdk.cairo_set_source_pixbuf(c, self.badge, 0, 0)
            c.paint()
            c.restore()
            hit(444, 162, 42, 42, self.show_about)
        if host == 1 or (
            not host and self.visible_panels[1] and 1 not in self.floating
        ):
            z = y
            y = frame(1, z, 208, N_("EQUALIZER"))
            if not self.fold[1]:
                button(13, z + 35, 50, 26, N_("ON"), lambda: toggle("on"), self.on)
                button(
                    64, z + 35, 64, 26, N_("AUTO"), lambda: toggle("auto"), self.auto
                )
                lcd(138, z + 28, 242, 40)
                for x in range(146, 378, 24):
                    box(x, z + 31, 1, 34, "#24322d")
                for k in (38, 48, 58):
                    box(141, z + k, 236, 1, "#24322d")
                c.set_source_rgb(*(rgb(gold) if nord else (1, 0.86, 0.1)))
                c.set_line_width(2)
                c.new_path()
                for i, g in enumerate(self.gains[1:]):
                    c.line_to(143 + 26 * i, z + 48 - g * 1.25)
                c.stroke()

                def preset(vals):
                    self.gains = [0] + vals
                    self.apply()

                button(
                    390,
                    z + 35,
                    97,
                    26,
                    N_("PRESETS"),
                    lambda: self.menu(
                        {k: lambda v=v: preset(v) for k, v in presets.items()}
                    ),
                )
                for j, t in enumerate(["+12 dB", "0 dB", "-12 dB"]):
                    text(80, z + 85 + j * 47, t, 10, white, True)
                for i, t in enumerate(
                    [
                        N_("PREAMP"),
                        "70",
                        "180",
                        "320",
                        "600",
                        "1K",
                        "3K",
                        "6K",
                        "12K",
                        "14K",
                        "16K",
                    ]
                ):
                    x = 34 if not i else 123 + (i - 1) * 39
                    lcd(x - 9, z + 74, 18, 111)
                    for k in range(79, 181, 4):
                        box(x - 4, z + k, 8, 3, "#fada20")
                    p = z + 129 - round(self.gains[i] * 4)
                    bevel(x - 15, p - 9, 30, 18, silver)
                    box(x - 10, p, 20, 2, ink)
                    if self.skin:
                        self.skin.paint(
                            c, "eqmain", (0, 164, 11, 11), (x - 15, p - 9, 30, 18)
                        )
                    text(x, z + 198, self.tr(t), 10, white, True)

                    def adjust(mx, my, i=i, mid=z + 129):
                        self.gains[i] = max(-12, min(12, round((mid - my) / 4)))
                        self.apply()

                    hit(x - 16, z + 72, 32, 114, adjust, True)
        if host == 2 or (
            not host and self.visible_panels[2] and 2 not in self.floating
        ):
            z = y
            height = self.panel_height(2)
            frame(2, z, height, N_("PLAYLIST"))
            if self.fold[2]:
                return
            list_height = height - 89
            lcd(12, z + 28, 457, list_height)
            lcd(470, z + 28, 18, list_height)
            imported_colors = self.skin.colors if self.skin else {}
            box(15, z + 31, 451, list_height - 6, imported_colors.get("normalbg", black))
            for j, row in enumerate(self.items[self.offset : self.offset + self.playlist_rows]):
                i = self.offset + j
                yy = z + 32 + j * 21
                if i in self.selected:
                    box(16, yy, 449, 21, imported_colors.get("selectedbg", "#263f70"))
                col = (
                    imported_colors.get("current", white)
                    if i == self.index
                    else imported_colors.get("normal", green)
                )
                text(21, yy + 16, f"{i+1:2}. {row[1]}"[:44], 14, col, False, True)
                text(
                    415,
                    yy + 16,
                    stamp(row[2]) if row[2] else "--:--",
                    14,
                    col,
                    False,
                    True,
                )
                hit(16, yy, 448, 21, i)
            limit = max(0, len(self.items) - self.playlist_rows)
            travel = list_height - 37
            bevel(470, z + 29 + round(travel * self.offset / (limit or 1)), 18, 35, bronze)
            hit(
                470,
                z + 28,
                18,
                list_height,
                lambda x, y: setattr(
                    self, "offset", round(limit * clamp((y - z - 46) / travel))
                ),
                True,
            )

            def select():
                self.selected = set() if self.selected else set(range(len(self.items)))

            def sort(reverse=False):
                self.played.clear()
                self.items.sort(key=lambda r: r[1].casefold(), reverse=reverse)
                self.selected.clear()
                if self.items:
                    self.index = next(
                        i for i, r in enumerate(self.items) if r is current
                    )

            bottom = z + height
            for j, (t, fn) in enumerate(
                [
                    (N_("ADD"), self.choose),
                    (N_("REM"), self.remove),
                    (N_("SEL"), select),
                    (
                        N_("MISC"),
                        lambda: self.menu(
                            {N_("Sort A–Z"): sort, N_("Sort Z–A"): lambda: sort(True)}
                        ),
                    ),
                ]
            ):
                button(12 + j * 54, bottom - 51, 52, 37, t, fn)
            lcd(233, bottom - 56, 177, 47)
            text(
                321,
                bottom - 39,
                stamp(sum(self.items[i][2] for i in self.selected))
                + "/"
                + stamp(sum(r[2] for r in self.items)),
                13,
                green,
                True,
                True,
            )
            for j, fn in enumerate(actions):
                symbol(icons[j], 247 + j * 18, bottom - 22, 10, gold)
                hit(238 + j * 18, bottom - 35, 18, 22, fn)
            text(352, bottom - 18, stamp(self.pos), 14, green, False, True)
            button(
                416, bottom - 56, 72, 47, N_("LIST OPTS"), lambda: self.menu(opts), size=10
            )

            # The bottom edge stays under the pointer as the window grows.
            for x in range(222, 280, 4):
                box(x, bottom - 8, 2, 4, "#9caac0")
                box(x + 1, bottom - 7, 1, 3, ink)
            if w is not None:
                w.grip_top = bottom - 9

            start_rows = self.playlist_rows
            def resize(mx, my):
                self.resize_playlist(start_rows + round((my - bottom + 5) / 21))

            hit(0, bottom - 9, 500, 9, resize, True)


if __name__ == "__main__":
    app = Player()
    app.show_all()
    app.first_launch(explicit_media=bool(sys.argv[1:]))
    if (
        len(sys.argv) == 2
        and sys.argv[1].startswith(("https://", "http://"))
        and youtube.is_youtube(sys.argv[1])
    ):
        app.youtube.open(sys.argv[1])
    elif sys.argv[1:]:
        app.add_files(sys.argv[1:], True)
    Gtk.main()
