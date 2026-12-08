#!/usr/bin/env bash
set -euo pipefail
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
for part in sensor_base sensor_base_2mm feather_base; do
  max=12.8
  if [[ $part == feather_base ]]; then max=25; fi
  for width in 8 "$max"; do
    openscad --hardwarnings -D "part=\"$part\"" -D "strap_width=$width" -o "$out/$part-$width.stl" hardware/enclosures.scad
    test -s "$out/$part-$width.stl"
  done
done
if openscad -D 'part="sensor_base"' -D strap_width=15 -o "$out/invalid.stl" hardware/enclosures.scad 2>"$out/errors"; then
  exit 1
fi
grep -q 'Sensor bases support straps' "$out/errors"
