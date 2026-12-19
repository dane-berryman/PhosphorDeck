"""Run with /usr/bin/python3 under either supported GDK backend."""

import subprocess, tempfile
from pathlib import Path
from player import Player, Gst, Gdk, Gtk, GLib, S, playlists


def run():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "Test tone.mp3"
        subprocess.run(
            [
                "gst-launch-1.0",
                "-q",
                "audiotestsrc",
                "num-buffers=300",
                "!",
                "audioconvert",
                "!",
                "lamemp3enc",
                "!",
                "filesink",
                f"location={path}",
            ],
            check=True,
        )
        for ext in ["m3u", "m3u8", "pls", "xspf"]:
            f = path.with_suffix("." + ext)
            playlists.save(f, [path.as_uri()])
            assert playlists.entries(f) == [path.as_uri()]
        for ext, content in [
            (
                "wpl",
                '<smil><body><seq><media src="Test tone.mp3"/></seq></body></smil>',
            ),
            ("asx", '<ASX><ENTRY><REF HREF="Test tone.mp3"/></ENTRY></ASX>'),
        ]:
            f = path.with_suffix("." + ext)
            f.write_text(content)
            assert playlists.entries(f) == [path.as_uri()]
        a = Player(persistent=False)
        sink = Gst.ElementFactory.make("fakesink")
        sink.props.sync = True
        a.player.props.audio_sink = sink
        a.show_all()
        a.add_files([path] * 3, True)

        def wait():
            GLib.timeout_add(700, Gtk.main_quit)
            Gtk.main()

        wait()
        assert a.pos > 0 and a.rate and max(a.level) > -75, a.info
        seek = next(h[4] for h in a.hits if h[5] and h[2] == 476)
        seek(250, 145)
        wait()
        assert a.pos > 3, a.pos
        a.pause()
        assert a.state == S.PAUSED
        a.play()
        a.advance()
        wait()
        assert a.index == 1 and a.pos > 0
        a.gains[1] = 6
        a.apply()
        assert a.bands[0].props.gain == 6
        a.undock(1)
        a.undock(2)
        wait()
        assert a.height == 210 and all(win.get_visible() for win in a.windows)
        assert a.near_edge(250, 220, 36) and not a.near_edge(250, 300, 36)
        a.dock(1)
        wait()
        assert a.height == 418 and not a.windows[1].get_visible()
        assert a.gains[1] == 6 and a.index == 1
        close = next(h[4] for h in a.hits if h[:2] == (474, 5))
        GLib.idle_add(close)
        wait()
        assert a.state == S.NULL and not any(win.get_visible() for win in a.windows)
        print(type(Gdk.Display.get_default()).__name__, "passed")


if __name__ == "__main__":
    run()
