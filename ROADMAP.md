# PhosphorDeck feature roadmap

Proposed release order for the current Python, GTK 3 and GStreamer player. Versions describe milestones, without calendar commitments. Linux Mint is the proposed first target. Classic skins and legacy plug-ins are provisionally interpreted as Winamp 2.x formats.

## 0.1 · Establish the baseline

- Build a Mint package using system dependencies. Target 7 MB compressed for the app and default artwork. Report installed size and extra downloads on a clean machine separately. The existing ZIP is a source snapshot.
- Restore volume, EQ, queue and panel state after restart. Handle missing files and avoid automatically reconnecting to saved streams.
- Run the existing smoke test and manually verify playback, docking and restart on X11 and Wayland.
- Extract translatable strings and separate visible button labels from action IDs before adding more artwork. Test long pseudo-translations and CJK glyphs in every panel.

## 0.2 · Desktop and browser controls

- Expose play, pause, previous, next, seek, metadata and playback state through [MPRIS](https://specifications.freedesktop.org/mpris-spec/latest/).
- Build an optional Chromium toolbar extension with a [native messaging host](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging) that forwards only allowed commands to MPRIS. Package the host separately and restrict it to the extension ID.
- Test state changes in both directions, a closed player and reconnect after restart. Add Firefox after validating its host registration separately.

## 0.3 · Classic skins and core translations

- Prototype local WSZ import for main, EQ and playlist panels. Map bitmap regions to the existing controls. Keep text accessible through translated menus and tooltips.
- Bound expanded archive size, reject unsafe paths and fall back to the built-in theme on errors. Test normal, shaded and detached panels at multiple scales. Publish a compatibility matrix for a representative skin collection before claiming full support.
- Ship reviewed gettext catalogs for German, French, Spanish, Russian, Polish, Italian, Dutch, Swedish, Simplified Chinese, Traditional Chinese, Japanese and Korean as available. Test font fallback, clipping and English fallback.

## 0.4 · Community library and expanded translations

- Start with a curated skin index with previews, author credit, redistribution permission, version and checksum. Verify downloads against a signed index and support removal and rollback.
- Add Turkish, Romanian, Brazilian Portuguese, Hungarian and Indonesian using the same review process.
- Keep executable downloads disabled until plug-in isolation, compatibility checks, review, revocation and recovery are tested.

## Independent feasibility tests

Run these early if any is a release requirement.

| Target | Test and decision |
| --- | --- |
| Windows 8 and newer | Inventory compatible Python, GTK and GStreamer builds. Test installation, playback and UI in an isolated clean Windows 8 VM and separately on supported Windows. Measure the bundled installer. If the stack cannot meet both constraints, decide whether to relax size or fund a separate port. [Windows 8 support ended in 2016](https://learn.microsoft.com/en-us/lifecycle/products/windows-8). |
| Native MP3 Surround | First test known discrete 5.1 audio with a multichannel sink and a route bypassing stereo balance. Then identify a redistributable decoder and verify channel identity using a genuine MP3 Surround reference file. [Stereo fallback](https://www.iis.fraunhofer.de/content/dam/iis/de/doc/ame/conference/AES-117-Convention_Spatial_AudioCoding-Next-generation_multi-channelaudio_AES6186.pdf#page=9) does not demonstrate surround decoding. |
| Legacy audio plug-ins | Identify specific DLLs and bitness. Prototype one DSP effect in a separate restricted Windows helper, evaluating Wine on Linux. Test latency, settings, crash recovery and automatic bypass. List working versions individually. Input, output and visualization plug-ins need separate tests. |
