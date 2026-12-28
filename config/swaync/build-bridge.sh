#!/usr/bin/env bash
set -euo pipefail

here=$(cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
src=$work/source
revision=1043ef98ec97a27e24192a726576fce807d2ee49 # SwayNC 0.12.6

git init -q "$src"
git -C "$src" fetch -q --depth=1 https://github.com/ErikReider/SwayNotificationCenter.git "$revision"
git -C "$src" checkout -q --detach FETCH_HEAD
git -C "$src" apply "$here/history.patch"
meson setup "$work/build" "$src" --buildtype=release --prefix=/usr --sysconfdir=/etc \
    -Dman-pages=false -Dsystemd-service=false -Dzsh-completions=false \
    -Dbash-completions=false -Dfish-completions=false
meson compile -C "$work/build" swaync
install -D -m 755 "$work/build/src/swaync" "${1:-$HOME/.local/bin/swaync-hyprcontrol}"
