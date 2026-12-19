from pathlib import Path
from urllib.parse import urlparse, unquote
import configparser
import xml.etree.ElementTree as ET

formats = {".m3u", ".m3u8", ".pls", ".xspf", ".wpl", ".asx"}
audio = {".mp3", ".ogg", ".wav", ".flac", ".m4a", ".aac", ".opus"}


def entries(path):
    p = Path(path).absolute()
    ext = p.suffix.lower()
    if p.is_dir():
        return [f.as_uri() for f in sorted(p.iterdir()) if f.suffix.lower() in audio]
    if ext not in formats:
        return [p.as_uri()]
    data = p.read_bytes()
    if ext in (".m3u", ".m3u8", ".pls"):
        try:
            s = data.decode("utf-8-sig")
        except UnicodeError:
            s = data.decode("cp1252", errors="replace")
        if ext == ".pls":
            c = configparser.ConfigParser(interpolation=None)
            c.read_string(s)
            sec = c[c.sections()[0]]
            raw = [
                sec[k]
                for k in sorted(
                    (k for k in sec if k.startswith("file") and k[4:].isdigit()),
                    key=lambda k: int(k[4:]),
                )
            ]
        else:
            raw = [
                x.strip()
                for x in s.splitlines()
                if x.strip() and not x.strip().startswith("#")
            ]
    else:
        raw = []
        for node in ET.fromstring(data).iter():
            tag = node.tag.split("}")[-1].lower()
            if tag == "location" and node.text:
                raw.append(node.text.strip())
            if tag in ("media", "ref"):
                raw.extend(
                    v for k, v in node.attrib.items() if k.lower() in ("src", "href")
                )
    out = []
    for x in raw:
        u = urlparse(x)
        if u.scheme in ("http", "https"):
            out.append(x)
        elif u.scheme in ("", "file"):
            name = unquote(u.path) if u.scheme or ext == ".xspf" else x
            out.append((p.parent / name.replace("\\", "/")).resolve().as_uri())
    return out


def save(path, uris):
    p = Path(path)
    if p.suffix.lower() == ".xspf":
        root = ET.Element("playlist", version="1", xmlns="http://xspf.org/ns/0/")
        tracks = ET.SubElement(root, "trackList")
        for uri in uris:
            ET.SubElement(ET.SubElement(tracks, "track"), "location").text = uri
        ET.ElementTree(root).write(p, encoding="utf-8", xml_declaration=True)
    elif p.suffix.lower() == ".pls":
        p.write_text(
            "[playlist]\n"
            + "".join(f"File{i}={u}\n" for i, u in enumerate(uris, 1))
            + f"NumberOfEntries={len(uris)}\nVersion=2\n",
            encoding="utf8",
        )
    else:
        p.write_text("#EXTM3U\n" + "".join(u + "\n" for u in uris), encoding="utf8")
