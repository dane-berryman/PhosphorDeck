#!/usr/bin/python3
"""Single-request native messaging bridge. Never accepts arbitrary D-Bus methods."""

import json, struct, sys
import dbus


def handle(message):
    command = message.get("command")
    if command not in ("PlayPause", "Previous", "Next", "Stop", "Status"):
        return {"error": "Unknown command"}
    try:
        bus = dbus.SessionBus()
        obj = bus.get_object(
            "org.mpris.MediaPlayer2.PhosphorDeck", "/org/mpris/MediaPlayer2"
        )
        player = "org.mpris.MediaPlayer2.Player"
        if command != "Status":
            getattr(dbus.Interface(obj, player), command)(timeout=2)
        props = dbus.Interface(obj, "org.freedesktop.DBus.Properties").GetAll(
            player, timeout=2
        )
        return {
            "state": props["PlaybackStatus"],
            "title": str(props["Metadata"].get("xesam:title", ""))[:256],
        }
    except dbus.DBusException:
        return {"error": "Open PhosphorDeck to use playback controls."}


if __name__ == "__main__":
    size = struct.unpack("=I", sys.stdin.buffer.read(4))[0]
    if size > 4096:
        sys.exit(1)
    reply = json.dumps(handle(json.loads(sys.stdin.buffer.read(size)))).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(reply)) + reply)
