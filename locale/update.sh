#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
xgettext --language=Python --from-code=UTF-8 --keyword=tr --keyword=N_ --package-name=PhosphorDeck --output=locale/phosphordeck.pot player.py controls.py skins.py
