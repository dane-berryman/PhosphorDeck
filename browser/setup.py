"""Register the native host and generate an unpacked extension per browser."""

import base64, json, hashlib, sys
from pathlib import Path
from shutil import copyfile

base = Path(__file__).resolve().parent
key = (base / "public.txt").read_text().strip()
extension_id = "".join(
    chr(97 + int(c, 16)) for c in hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
)
firefox_id = "controls@phosphordeck.local"
locations = {
    "firefox": ".mozilla/native-messaging-hosts",
    "chrome": ".config/google-chrome/NativeMessagingHosts",
    "chromium": ".config/chromium/NativeMessagingHosts",
}
if len(sys.argv) != 2 or sys.argv[1] not in locations:
    sys.exit("Choose firefox, chrome or chromium")
browser = sys.argv[1]
output = base / browser
output.mkdir(exist_ok=True)
for f in (base / "extension").iterdir():
    copyfile(f, output / f.name)
commands = {
    k: {"suggested_key": {"default": "Alt+Shift+" + keyname}, "description": k}
    for k, keyname in zip(["Previous", "PlayPause", "Next", "Stop"], "ZXBV")
}
manifest = dict(
    name="PhosphorDeck",
    version="1.0",
    manifest_version=3,
    permissions=["nativeMessaging"],
    commands=commands,
    action={"default_popup": "popup.html"},
)
host = dict(
    name="org.phosphordeck.controls",
    description="PhosphorDeck playback controls",
    path=str(base / "host.py"),
    type="stdio",
)
if browser == "firefox":
    manifest.update(
        background={"scripts": ["commands.js"]},
        browser_specific_settings={
            "gecko": {
                "id": firefox_id,
                "data_collection_permissions": {"required": ["none"]},
            }
        },
    )
    host["allowed_extensions"] = [firefox_id]
else:
    manifest.update(key=key, background={"service_worker": "commands.js"})
    host["allowed_origins"] = ["chrome-extension://" + extension_id + "/"]
(output / "manifest.json").write_text(json.dumps(manifest, indent=2))
folder = Path.home() / locations[browser]
folder.mkdir(parents=True, exist_ok=True)
(base / "host.py").chmod(0o755)
(folder / (host["name"] + ".json")).write_text(json.dumps(host, indent=2))
print(output)
