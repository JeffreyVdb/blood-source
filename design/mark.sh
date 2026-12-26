#!/bin/sh
# Writes every file in ui/brand/. Needs node, rsvg-convert and ImageMagick.
set -eu
cd "$(dirname "$0")/.."
node design/mark.mjs
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT
for s in 16 32 48; do rsvg-convert -w $s -h $s ui/brand/favicon.svg -o "$tmp/$s.png"; done
magick "$tmp/16.png" "$tmp/32.png" "$tmp/48.png" ui/brand/favicon.ico
rsvg-convert -w 180 -h 180 ui/brand/app-icon.svg -o ui/brand/apple-touch-icon.png
rsvg-convert -w 192 -h 192 ui/brand/app-icon.svg -o ui/brand/icon-192.png
rsvg-convert -w 512 -h 512 ui/brand/app-icon.svg -o ui/brand/icon-512.png
