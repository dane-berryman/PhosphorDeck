"""Cinnamon and other MPRIS clients, on the user's session bus."""

import dbus as d
import dbus.service as service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

ROOT = "org.mpris.MediaPlayer2"
PLAYER = ROOT + ".Player"
PROPS = "org.freedesktop.DBus.Properties"
NAME = ROOT + ".PhosphorDeck"
PATH = "/org/mpris/MediaPlayer2"


class Controls(service.Object):
    def __init__(self, a):
        DBusGMainLoop(set_as_default=True)
        self.bus = d.SessionBus()
        self.name = service.BusName(NAME, bus=self.bus, do_not_queue=True)
        super().__init__(self.name, PATH)
        self.a = a
        self.last = {}
        self.timer = GLib.timeout_add(200, self.update)

    def close(self):
        GLib.source_remove(self.timer)
        self.remove_from_connection()
        self.name = None

    @service.method(ROOT)
    def Raise(self):
        self.a.present()

    @service.method(ROOT)
    def Quit(self):
        GLib.idle_add(self.a.close)

    @service.method(PLAYER)
    def Play(self):
        if self.a.current_track:
            self.a.play()

    @service.method(PLAYER)
    def Pause(self):
        if self.a.state.value_nick == "playing":
            self.a.pause()

    @service.method(PLAYER)
    def PlayPause(self):
        if self.a.current_track:
            self.a.pause()

    @service.method(PLAYER)
    def Stop(self):
        self.a.stop()

    @service.method(PLAYER)
    def Next(self):
        if self.a.items:
            self.a.advance()

    @service.method(PLAYER)
    def Previous(self):
        if self.a.items:
            self.a.advance(-1)

    @service.method(PLAYER, in_signature="x")
    def Seek(self, offset):
        self.a.seek(self.a.pos + offset / 1e6)

    @service.method(PLAYER, in_signature="ox")
    def SetPosition(self, track, position):
        if track == self.track():
            self.a.seek(position / 1e6)

    @service.signal(PLAYER, signature="x")
    def Seeked(self, position):
        pass

    def track(self):
        return (
            d.ObjectPath(
                "/org/mpris/MediaPlayer2/track/t" + str(id(self.a.current_track))
            )
            if self.a.current_track
            else None
        )

    @service.method(PROPS, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        if interface == ROOT:
            return dict(
                CanQuit=True,
                CanRaise=True,
                HasTrackList=False,
                Identity="PhosphorDeck",
                DesktopEntry="retro-mp3-player",
                SupportedUriSchemes=d.Array([], signature="s"),
                SupportedMimeTypes=d.Array([], signature="s"),
            )
        if interface != PLAYER:
            return {}
        a = self.a
        has = bool(a.current_track)
        meta = d.Dictionary(signature="sv")
        if has:
            uri, title, duration = a.current_track
            meta.update(
                {
                    "mpris:trackid": self.track(),
                    "xesam:title": title,
                    "mpris:length": d.Int64(duration * 1e6),
                }
            )
            if uri.startswith("file:"):
                meta["xesam:url"] = uri
        return dict(
            PlaybackStatus={"playing": "Playing", "paused": "Paused"}.get(
                a.state.value_nick, "Stopped"
            ),
            Metadata=meta,
            Position=d.Int64(a.pos * 1e6),
            Volume=float(a.vol),
            LoopStatus="Playlist" if a.repeat else "None",
            Shuffle=a.shuffle,
            Rate=1.0,
            MinimumRate=1.0,
            MaximumRate=1.0,
            CanControl=True,
            CanGoNext=bool(a.items),
            CanGoPrevious=bool(a.items),
            CanPlay=has,
            CanPause=has,
            CanSeek=has and duration > 0 and a.state.value_nick != "null",
        )

    @service.method(PROPS, in_signature="ss", out_signature="v")
    def Get(self, interface, key):
        return self.GetAll(interface)[key]

    @service.method(PROPS, in_signature="ssv")
    def Set(self, interface, key, value):
        if interface != PLAYER:
            raise ValueError(key)
        if key == "Volume":
            self.a.vol = min(1.0, max(0.0, float(value)))
            self.a.apply()
        elif key == "Shuffle":
            self.a.shuffle = bool(value)
            self.a.played.clear()
        elif key == "LoopStatus" and value in ("None", "Playlist"):
            self.a.repeat = value == "Playlist"
        elif key != "Rate" or value != 1.0:
            raise ValueError(key)
        self.update()

    @service.signal(PROPS, signature="sa{sv}as")
    def PropertiesChanged(self, interface, changes, invalid):
        pass

    def update(self):
        values = self.GetAll(PLAYER)
        changes = {
            k: v for k, v in values.items() if k != "Position" and self.last.get(k) != v
        }
        if changes:
            self.PropertiesChanged(PLAYER, changes, [])
        self.last = values
        return True
