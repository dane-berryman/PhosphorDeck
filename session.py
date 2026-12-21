"""Private per-user session, atomically replaced after changes."""

import json, os, tempfile, math
from pathlib import Path
from urllib.parse import urlparse, unquote
from gi.repository import GLib


def directory():
    return Path(GLib.get_user_config_dir()) / "phosphordeck"


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


fields = "vol balance gains on auto shuffle repeat fold visible_panels playlist_rows index offset items folders skin_name".split()


class Session:
    def __init__(self, app):
        self.app = app
        self.path = directory() / "session.json"
        self.last = None
        try:
            d = json.loads(self.path.read_text())
            if not isinstance(d, dict):
                return
            for k in ("on", "auto", "shuffle", "repeat"):
                if type(d.get(k)) is bool:
                    setattr(app, k, d[k])
            for k in ("vol", "balance"):
                if isinstance(d.get(k), (int, float)) and 0 <= d[k] <= 1:
                    setattr(app, k, d[k])
            for k in ("fold", "visible_panels", "gains"):
                v = d.get(k)
                if (
                    isinstance(v, list)
                    and len(v) == len(getattr(app, k))
                    and all(
                        isinstance(n, (int, float))
                        and (-12 <= n <= 12 if k == "gains" else n in (0, 1))
                        for n in v
                    )
                ):
                    setattr(app, k, v)
            app.visible_panels[0] = 1
            app.floating = {i for i in d.get("floating", []) if i in (1, 2)}
            if isinstance(d.get("folders"), list):
                app.folders = [
                    x
                    for x in d["folders"]
                    if isinstance(x, str) and Path(x).is_absolute()
                ]
            for k in ("skin_name",):
                if isinstance(d.get(k), str):
                    setattr(app, k, d[k])
            index = int(d.get("index", 0))
            for i, row in enumerate(d.get("items", [])):
                if not isinstance(row, list) or len(row) != 3:
                    continue
                uri, title, seconds = row
                if (
                    not isinstance(uri, str)
                    or not isinstance(title, str)
                    or not isinstance(seconds, (int, float))
                    or not math.isfinite(seconds)
                ):
                    continue
                u = urlparse(uri)
                if u.scheme not in ("http", "https") and not (
                    u.scheme == "file" and Path(unquote(u.path)).is_file()
                ):
                    continue
                if i < index:
                    app.index += 1
                app.items.append(row)
            app.index = max(0, min(app.index, len(app.items) - 1))
            app.playlist_rows = min(100, max(3, int(d.get("playlist_rows", 7))))
            app.offset = max(0, min(int(d.get("offset", 0)), len(app.items) - app.playlist_rows))
        except (OSError, ValueError, TypeError, OverflowError):
            pass

    def save(self):
        data = json.dumps(
            dict(
                {k: getattr(self.app, k) for k in fields},
                floating=sorted(self.app.floating),
            )
        ).encode()
        if data != self.last:
            try:
                write(self.path, data)
                self.last = data
            except OSError as e:
                self.app.info = str(e)
        return True
