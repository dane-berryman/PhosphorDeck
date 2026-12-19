"""Optional live test. Supply one public YouTube video and one playlist URL."""

import sys, time
from player import Player, GLib, Gst, S
from youtube import canonical


def wait_for(condition, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        loop = GLib.MainLoop()
        GLib.timeout_add(100, loop.quit)
        loop.run()
        if app.state == S.NULL and not app.youtube.job and app.info:
            raise AssertionError(app.info)
        if condition():
            return
    raise AssertionError(app.info or "Timed out waiting for audio")


if __name__ == "__main__":
    video, playlist = sys.argv[1:]
    assert "list=" in canonical(playlist)
    assert canonical("https://youtu.be/qgl2mA2Vu70?si=share").endswith("v=qgl2mA2Vu70")
    app = Player(persistent=False)
    sink = Gst.ElementFactory.make("fakesink")
    sink.props.sync = True
    app.player.props.audio_sink = sink
    app.show_all()
    try:
        for url in (video, playlist):
            app.prompt = lambda title: url
            before = len(app.items)
            app.stream()
            wait_for(lambda: app.pos > 0.5 and app.rate > 0, 125)
            assert app.index == before and app.player.props.n_video == 0
            assert len(app.items) == 1 if not before else len(app.items) > 2
            assert all(
                row[0].startswith("https://www.youtube.com/watch?v=")
                for row in app.items
            )
            print(
                "Audio only",
                app.rate,
                "kHz",
                len(app.items) - before,
                "added",
                flush=True,
            )
            app.stop()
        app.advance()
        wait_for(lambda: app.pos > 0.5, 50)
        assert app.index == 2 and app.player.props.n_video == 0
        app.advance()
        app.stop()
        assert app.state == S.NULL and app.youtube.job is None
        print("Next and cancellation passed")
    finally:
        app.destroy()
