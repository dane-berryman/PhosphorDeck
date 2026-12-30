# PhosphorDeck

PhosphorDeck is part of [BlueWren OS](https://github.com/dane-berryman/BlueWren-OS), a Cinnamon desktop project for Fedora.

Run `./player.py` or pass music and playlist paths as arguments. GTK 3 selects the desktop backend. Use `GDK_BACKEND=x11` or `GDK_BACKEND=wayland` to force one.

Mint and Ubuntu dependencies include python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-gstreamer-1.0, gir1.2-gst-plugins-base-1.0, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good and a GStreamer audio output such as gstreamer1.0-pulseaudio.

- ADD or eject appends music or playlists. The first addition begins playback. LIST OPTS includes folder import and saving. Save as M3U, M3U8, PLS or XSPF. XML WPL and ASX are import only. Local paths resolve relative to the playlist. HTTP links may stream over the network.
- Double-click to play a row. Ctrl-click selects multiple rows. SEL toggles all or none. REM removes selected rows or the current row from the queue. MISC sorts titles.
- Space pauses or resumes. Left and Right seek five seconds. L adds files. Escape stops. Delete removes rows.
- AUTO lowers preamp gain to compensate for the largest EQ boost. Repeat loops the queue. The small square rolls up a panel. Drag a title bar to move the stack.
- The queue, current track, volume, balance, EQ, repeat, shuffle, library folders, active skin and panel visibility, docking and roll-up states are saved every three seconds and on exit in `$XDG_CONFIG_HOME/phosphordeck/session.json` (normally `~/.config/phosphordeck/session.json`). Stream addresses are stored in this private file. Missing local files are skipped on restart. Restored tracks and streams wait for Play. Use one instance to avoid conflicting session saves.

Run `/usr/bin/python3 smoke_test.py` with gstreamer1.0-tools to test playlist parsing, MP3 decoding, spectrum, seek, transport and EQ using a silent sink.

## Detachable panels

Drag the playlist’s bottom edge up or down to change the number of visible tracks. The grip works in the stack and in a separate window. PhosphorDeck remembers the height on restart.

Drag the Equalizer or Playlist title bar away from the stack to open it in its own window. To dock it again, release over the bottom edge of the main player or the attached stack. The Equalizer always sits above the Playlist when both are docked. Double-click either panel title bar to toggle docking.

On Wayland, the desktop places newly detached windows. Shift-drag a detached title bar to reposition its window. For docking, use a normal drag and release just inside the bottom edge.

The main X closes all windows and stops playback. Each panel's X hides just that panel. Use EQ or PL to bring it back.

## First launch

The Alpaca Protocol plays once on the first launch of a new user profile. Opening a file or URL on that launch takes priority and skips the intro. The intro stays out of the queue and saved playlists. Stopping it, closing the app or enabling Repeat does not cause it to play again.

## YouTube and YouTube Music

Press **Ctrl+L** and paste a public video or playlist URL. A link with a `list=` parameter adds the available playlist entries in order, then starts the first new track. A single video, including a continuous DJ mix, adds one track. Radio mixes are limited to 100 entries. Press Stop to cancel loading. You can also pass a single quoted URL to the launcher.

The player requests audio-only HTTPS formats and refreshes the playback URL each time a track starts. The saved queue contains normal watch links. Restoring the queue does not contact YouTube until you start playback. Private, subscription-only or region-restricted videos may be unavailable.

Use a recent `yt-dlp`, Node.js 22 or newer and GStreamer WebM/Opus support. This Mint installation uses yt-dlp 2026.08.19 from Ubuntu backports extracted under `~/.local/share/phosphordeck/youtube`. On other machines the player falls back to `yt-dlp` on PATH. The source archive does not bundle yt-dlp.

## Playback and library

Install `python3-dbus` for MPRIS and `python3-mutagen` for local tag editing. F2 opens the shortcut guide from any player panel. The focused player handles these shortcuts. Text fields in dialogs keep their normal editing commands.

| Keys | Action |
| --- | --- |
| Z, X, C, V, B | Previous, restart current track, pause/resume, stop, next |
| Shift+V | Fade out over two seconds and stop |
| Left, Right / Up, Down | Seek ±5 seconds / adjust volume in 5% steps |
| J / Ctrl+J | Find a queued file / jump to seconds, mm:ss or h:mm:ss |
| Alt+W / Alt+L / Alt+G | Roll up the main player / toggle the searchable library / toggle equalizer |
| Ctrl+P / Esc | Preferences / close the dialog |
| F1 / F2 | About / keyboard help |
| Alt+3 | Edit local tags. Save writes the current file. Cancel stops the remaining batch. |
| Ctrl+L / Shift+L | Play a YouTube link or HTTP(S) stream / play a folder |
| Ctrl+N / Ctrl+O / Ctrl+S | Clear queue / replace from files or playlists / save queue |
| Ctrl+Shift+R / Ctrl+R | Randomize / reverse the queue while keeping the current track |
| 1 through 0 / Q through P | Raise / lower the corresponding band by 1 dB with an imported classic skin |
| N / Tab | Enable or bypass EQ / lower preamp by 1 dB |
| Keypad 4, 5, 6 / 7, 9 | Previous, restart, next / seek ±5 seconds |
| Keypad 1, 3 / 8, 2 | Move ten tracks / raise or lower volume |

Alt+L includes queued tracks and searches added folders recursively. The list is rebuilt when you open the library. Select a track and press Enter to play it.

## Built-in themes and classic skins

Choose **Skins** from the menu or Preferences. **Nord** is the default for new profiles, with a Polar Night interface, Frost readouts, and Aurora spectrum peaks. Select **PhosphorDeck Classic** to use the original look. The player keeps saved skin selections across upgrades and launches. [Nord palette](https://www.nordtheme.com/docs/colors-and-palettes/)

Click **Import skin** to select a local classic WSZ file. You can also pass a WSZ file to `player.py`. **Remove skin** deletes the installed copy of an imported skin.

The importer uses matching regions of MAIN, TITLEBAR, CBUTTONS, NUMBERS, VOLUME, BALANCE, POSBAR, EQMAIN and PLEDIT bitmaps plus playlist text colors. It retains the native layout, fonts, controls and About icon. Artwork may not align exactly. Modern WAL, scripts, plug-ins and custom window shapes are unsupported. Import limits are 16 MiB compressed, 32 MiB expanded, 256 entries and 2048 pixels per bitmap dimension. No archive paths are extracted.

## Desktop and browser

Cinnamon can control the player through `org.mpris.MediaPlayer2.PhosphorDeck` on the user session bus. The desktop chooses which player receives global media keys. No system shortcuts are overwritten.

The optional browser controller uses native messaging. It accepts previous, play/pause, next, stop and status, and returns the playback state and track title. It does not run a web server. To register the host for a native browser installation, run one command in this project folder.

- Firefox — `python3 browser/setup.py firefox`. In `about:debugging#/runtime/this-firefox`, choose Load Temporary Add-on and select `browser/firefox/manifest.json`. This development installation lasts until Firefox restarts.
- Chrome or Chromium — `python3 browser/setup.py chrome` or `python3 browser/setup.py chromium`. Enable developer mode in the extensions page and load the generated browser-specific folder unpacked.

Use the toolbar popup or Alt+Shift+Z/X/B/V for previous, play/pause, next and stop. Browser shortcuts may be reassigned through the browser's extension shortcuts settings. Rerun setup after moving the project. To remove, unload the extension and delete `org.phosphordeck.controls.json` from the browser's native messaging host folder listed in `browser/setup.py`.

## Translations and testing

The app ships in English and loads gettext catalogs using your session language. See [contributor instructions](locale/README.md).

Run `dbus-run-session -- python3 integration_test.py` with `python3-pil`, Mutagen, python3-dbus and GStreamer tools. The test uses temporary files, a synthetic skin, a silent sink and the native browser bridge. It does not install a browser extension.
