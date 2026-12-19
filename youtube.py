"""Resolve YouTube links on demand. Only stable watch URLs enter the queue."""

import json, re, sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from gi.repository import Gio, GLib


def is_youtube(url):
    host = urlparse(url).hostname or ""
    return host in (
        "youtube.com",
        "youtu.be",
        "www.youtu.be",
        "youtube-nocookie.com",
    ) or host.endswith((".youtube.com", ".youtube-nocookie.com"))


def watch(video):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video or ""):
        raise ValueError
    return "https://www.youtube.com/watch?v=" + video


def canonical(url):
    u = urlparse(url)
    q = parse_qs(u.query)
    if "list" in q:
        playlist = q["list"][0]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", playlist):
            raise ValueError
        # Radio mixes require a seed video.
        if playlist.startswith("RD") and "v" in q:
            return watch(q["v"][0]) + "&list=" + playlist
        return "https://www.youtube.com/playlist?list=" + playlist
    parts = u.path.strip("/").split("/")
    if u.hostname in ("youtu.be", "www.youtu.be"):
        return watch(parts[0])
    if parts[0] in ("shorts", "live", "embed") and len(parts) > 1:
        return watch(parts[1])
    return watch(q.get("v", [""])[0])


class Resolver:
    def __init__(self, app):
        self.app = app
        self.job = None
        self.timer = None
        self.agent = None

    def source(self, player, src):
        if self.agent and src.find_property("user-agent"):
            src.set_property("user-agent", self.agent)

    def cancel(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        if self.job:
            self.job.force_exit()
            self.job = None
        self.agent = None

    def run(self, url, playlist, ready):
        self.cancel()
        tr = self.app.tr
        self.app.info = (
            tr("Loading YouTube playlist…")
            if playlist
            else tr("Loading YouTube audio…")
        )
        local = (
            Path(GLib.get_user_data_dir())
            / "phosphordeck/youtube/usr/lib/python3/dist-packages/yt_dlp/__main__.py"
        )
        command = [sys.executable, str(local)] if local.is_file() else ["yt-dlp"]
        args = command + [
            "--ignore-config",
            "--no-warnings",
            "--simulate",
            "--no-progress",
            "--socket-timeout",
            "12",
            "--retries",
            "1",
            "--extractor-retries",
            "1",
            "--js-runtimes",
            "node",
        ]
        if playlist:
            args += [
                "--flat-playlist",
                "--yes-playlist",
                "--ignore-errors",
                "--print",
                "%(.{id,title,duration,availability})j",
            ]
            if "list=RD" in url:
                args += ["--playlist-end", "100"]
        else:
            args += [
                "--no-playlist",
                "--check-formats",
                "-f",
                "bestaudio[protocol=https][acodec=opus]/bestaudio[protocol=https]",
                "--print",
                "%(.{id,title,duration,url,http_headers})j",
            ]
        try:
            proc = Gio.Subprocess.new(
                args + ["--", url],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
            )
        except GLib.Error:
            self.app.info = tr("Install yt-dlp to play YouTube links")
            return
        self.job = proc

        def timeout():
            self.timer = None
            self.cancel()
            self.app.info = tr("YouTube request timed out")
            return False

        self.timer = GLib.timeout_add_seconds(120 if playlist else 45, timeout)

        def finished(process, result):
            if self.job is not process:
                return
            self.job = None
            GLib.source_remove(self.timer)
            self.timer = None
            try:
                _, out, err = process.communicate_utf8_finish(result)
                entries = [json.loads(line) for line in out.splitlines() if line]
                if not entries:
                    raise ValueError
                self.app.info = ""
                ready(entries)
            except (GLib.Error, ValueError, KeyError, TypeError, IndexError):
                self.app.info = tr(
                    "YouTube unavailable. Check the link, network and yt-dlp version."
                )

        proc.communicate_utf8_async(None, None, finished)

    def open(self, url):
        a = self.app
        try:
            url = canonical(url)
        except ValueError:
            a.info = a.tr("Enter a YouTube video or playlist URL")
            return
        a.stop()
        if "list=" in url:

            def populate(entries):
                rows = []
                for entry in entries:
                    if entry.get("availability") in (
                        "private",
                        "premium_only",
                        "subscriber_only",
                        "needs_auth",
                    ) or entry.get("title") in ("[Private video]", "[Deleted video]"):
                        continue
                    try:
                        uri = watch(entry.get("id"))
                    except ValueError:
                        continue
                    rows.append(
                        [
                            uri,
                            entry.get("title") or entry["id"],
                            entry.get("duration") or 0,
                        ]
                    )
                if not rows:
                    raise ValueError
                first = len(a.items)
                a.items.extend(rows)
                a.play(first)

            self.run(url, True, populate)
        else:
            a.items.append([url, "YouTube", 0])
            a.play(len(a.items) - 1)

    def resolve(self, row):
        a = self.app

        def play(entries):
            entry = entries[0]
            if not entry["url"].startswith("https://"):
                raise ValueError
            row[1] = entry.get("title") or row[1]
            row[2] = entry.get("duration") or row[2]
            self.agent = (entry.get("http_headers") or {}).get("User-Agent")
            a.start_audio(entry["url"])

        try:
            url = canonical(row[0])
        except ValueError:
            a.info = a.tr("Enter a YouTube video or playlist URL")
            return
        self.run(url, False, play)
