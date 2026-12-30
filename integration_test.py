"""Run under dbus-run-session, with temporary settings and silent playback."""

import io, zipfile, os, tempfile, subprocess, json, struct
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from mutagen.easyid3 import EasyID3

temp = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = temp.name
from player import Player, Gtk, Gdk, Gst, GLib, S, skins


def wait(ms=250):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, lambda: loop.quit())
    loop.run()


def key(name, mods=0):
    assert a.key(
        a, SimpleNamespace(keyval=Gdk.keyval_from_name(name), state=mods)
    ), name


def bridge(command):
    data = json.dumps({"command": command}).encode()
    p = subprocess.Popen(
        ["./browser/host.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    p.stdin.write(struct.pack("=I", len(data)) + data)
    p.stdin.close()
    for _ in range(50):
        wait(30)
        if p.poll() is not None:
            break
    assert p.poll() == 0
    return json.loads(p.stdout.read()[4:])


def dialog_response(text=None, response=Gtk.ResponseType.OK, skin_id=None):
    def respond():
        dialog = next(
            w
            for w in Gtk.Window.list_toplevels()
            if isinstance(w, Gtk.Dialog) and w.get_visible()
        )
        if text:
            entry = next(
                x
                for x in dialog.get_content_area().get_children()
                if isinstance(x, Gtk.Entry)
            )
            entry.set_text(text)
        if skin_id is not None:
            children = dialog.get_content_area().get_children()
            combo = next(x for x in children if isinstance(x, Gtk.ComboBoxText))
            combo.set_active_id(skin_id)
        dialog.response(response)

    GLib.timeout_add(100, respond)


root = Path(temp.name)
tone = root / "music.mp3"
subprocess.run(
    [
        "gst-launch-1.0",
        "-q",
        "audiotestsrc",
        "num-buffers=650",
        "!",
        "audioconvert",
        "!",
        "lamemp3enc",
        "!",
        "filesink",
        f"location={tone}",
    ],
    check=True,
)


def player():
    p = Player()
    sink = Gst.ElementFactory.make("fakesink")
    sink.props.sync = True
    p.player.props.audio_sink = sink
    p.show_all()
    wait()
    return p


a = player()
assert a.controls
assert a.skin_name == skins.NORD and a.skin is None
a.repeat = True
a.first_launch()
wait(500)
assert a.intro and a.pos > 0 and not a.items
assert bridge("Status")["title"] == "The Alpaca Protocol"
a.session.save()
assert not json.loads(a.session.path.read_text())["items"]
a.seek(a.intro[2] - 0.5)
wait(1400)
assert a.state == S.NULL and not a.intro
a.repeat = False
a.close()
wait()
a = player()
a.first_launch()
assert a.state == S.NULL and not a.items and not a.intro
print("First launch, repeat suppression and restart passed")
a.add_files([tone] * 15, True)
wait(600)
assert bridge("Status")["state"] == "Playing"
assert bridge("PlayPause")["state"] == "Paused"
assert bridge("PlayPause")["state"] == "Playing"
assert bridge("Quit")["error"] == "Unknown command"
key("Right")
wait()
assert a.pos >= 5
key("Left")
wait()
assert a.pos < 4
key("x")
wait()
assert a.pos < 1
key("c")
assert a.state == S.PAUSED
key("c")
key("b")
assert a.index == 1
key("z")
assert a.index == 0
key("KP_3")
assert a.index == 10
key("KP_1")
assert a.index == 0
key("Up")
assert a.vol == 0.7
ctrl = Gdk.ModifierType.CONTROL_MASK
alt = Gdk.ModifierType.MOD1_MASK
shift = Gdk.ModifierType.SHIFT_MASK
key("r", ctrl)
assert a.index == 14
old = a.items[a.index]
key("R", ctrl | shift)
assert a.items[a.index] is old
key("g", alt)
assert not a.visible_panels[1]
key("w", alt)
assert a.fold[0]
key("w", alt)
key("Tab")
assert a.gains[0] == -1
key("n")
assert not a.on
dialog_response("0:04")
key("j", ctrl)
wait()
assert 4 <= a.pos < 6
dialog_response("music")
key("j")
assert a.index == 0
dialog_response(response=Gtk.ResponseType.CANCEL)
key("p", ctrl)
dialog_response(response=Gtk.ResponseType.CANCEL)
key("l", alt)
key("V", shift)
wait(2300)
assert a.state == S.NULL and a.vol == 0.7
dialog_response("Edited")
key("3", alt)
assert EasyID3(tone)["title"] == ["Edited"]
skin = root / "classic.wsz"
with zipfile.ZipFile(skin, "w") as z:
    for name in (
        "MAIN",
        "EQMAIN",
        "PLEDIT",
        "CBUTTONS",
        "NUMBERS",
        "POSBAR",
        "VOLUME",
        "BALANCE",
        "TITLEBAR",
    ):
        buf = io.BytesIO()
        Image.new("RGB", (310, 450), "#dd44cc").save(buf, "BMP")
        z.writestr("theme/" + name + ".BMP", buf.getvalue())
    z.writestr("theme/PLEDIT.TXT", "[Text]\nNormal=#33ff22")
with io.BytesIO() as bad:
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../main.bmp", b"BM")
    try:
        skins.Skin(bad.getvalue())
    except ValueError as e:
        assert "Unsafe" in str(e)
    else:
        raise AssertionError("Unsafe skin accepted")
skins.install(a, skin)
dialog_response(response=Gtk.ResponseType.CLOSE)
skins.manage(a)
assert a.skin.colors["normal"] == "#33ff22"
key("1")
assert a.gains[1] == 1
key("q")
assert a.gains[1] == 0
key("g", alt)
a.undock(1)
wait()

def drag_bottom(view, delta):
    from types import SimpleNamespace
    y = view.get_allocated_height() - 5
    for kind, pos in [(Gdk.EventType.BUTTON_PRESS, y),
                      (Gdk.EventType.MOTION_NOTIFY, y + delta),
                      (Gdk.EventType.BUTTON_RELEASE, y + delta)]:
        a.event_handler(view, SimpleNamespace(x=250, y=pos, type=kind, button=1))
    wait()

drag_bottom(a.canvas, 84)
assert a.playlist_rows == 11 and a.canvas.get_allocated_height() == 542
a.undock(2)
wait()
assert a.views[2].get_allocated_height() == 332
drag_bottom(a.views[2], -42)
assert a.playlist_rows == 9 and a.views[2].get_allocated_height() == 290
a.dock(2)
wait()
assert a.canvas.get_allocated_height() == 500

a.items.extend(
    [
        ["file:///nonexistent-file.mp3", "Gone", 0],
        ["https://example.invalid/live", "Stream", 0],
    ]
)
a.close()
wait()
a = player()
assert a.vol == 0.7 and a.gains[0] == -1 and a.skin and a.floating == {1}
assert a.playlist_rows == 9
assert len(a.items) == 16 and a.state == S.NULL and a.items[-1][1] == "Stream"
key("n", ctrl)
assert not a.items
a.close()
wait()
print(
    "Session, MPRIS, browser bridge, shortcuts, dialogs, tags and synthetic WSZ passed"
)

a = player()
dialog_response(skin_id=skins.NORD, response=Gtk.ResponseType.CLOSE)
skins.manage(a)
assert a.skin is None and a.skin_name == skins.NORD
a.close()
wait()
a = player()
assert a.skin is None and a.skin_name == skins.NORD
dialog_response(skin_id="classic", response=Gtk.ResponseType.CLOSE)
skins.manage(a)
assert a.skin is None and a.skin_name == ""
a.close()
wait()
a = player()
assert a.skin is None and a.skin_name == ""
a.close()
wait()
print("Nord default, theme selection, and saved Classic preference passed")
