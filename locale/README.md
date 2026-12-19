# Translating PhosphorDeck

English is the fallback. Start from [phosphordeck.pot](phosphordeck.pot). From the project root, use gettext tools with your locale code in place of de.

```sh
msginit --locale=de --input=locale/phosphordeck.pot --output-file=locale/de.po
# Translate the msgstr entries in locale/de.po.
mkdir -p locale/de/LC_MESSAGES
msgfmt --check locale/de.po -o locale/de/LC_MESSAGES/phosphordeck.mo
LANGUAGE=de ./player.py
```

Keep button labels short, preserve keyboard combinations, and check the main, equalizer and playlist panels. Send the PO file with your contribution. The browser extension is separate and currently English only.

After source changes, run `./locale/update.sh` and merge the updated template with `msgmerge --update locale/de.po locale/phosphordeck.pot`.
