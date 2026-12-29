#!/usr/bin/env bash
# Build the enclosure: cables, fit check, STL and 3MF, and (optional) renders.
#
#   case/build.sh             # everything except renders
#   case/build.sh --render    # also docs/images/*.jpg, needs Blender 4.x
#
# Needs docker (openscad/openscad) and Python with case/requirements.txt.
# PYTHON and BLENDER override the programs used.
set -euo pipefail

CASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-python3}"
BLENDER="${BLENDER:-blender}"
IMAGE="${OPENSCAD_IMAGE:-openscad/openscad:latest}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$CASE/stl" "$CASE/3mf" "$WORK/fit" "$WORK/colour"

export CASE IMAGE WORK
export_one() { # export_one <part> <colour or empty> <file under $WORK>
    if ! docker run --rm --network none --memory 1g --memory-swap 1g \
        -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$CASE:/case:ro" -v "$WORK:/out" -w /case "$IMAGE" \
        openscad --hardwarnings --export-format binstl -D "part=\"$1\"" -D "only=\"$2\"" \
        -o "/out/$3" node_case.scad >"$WORK/${3//\//_}.log" 2>&1; then
        echo "export failed: $1 $2" >&2
        cat "$WORK/${3//\//_}.log" >&2
        return 1
    fi
}
export -f export_one
run_exports() { xargs -P 5 -L 1 bash -c 'export_one "$1" "${3:-}" "$2"' _; }

echo "== cables"
"$PY" "$CASE/tools/gen_cables.py"

echo "== parts"
{
    for p in body lid power_plate; do echo "$p $p.stl"; done
    for p in raw_body raw_lid raw_power_plate c_hardware c_ties c_pi c_stick1090 c_stick978 c_filter \
        c_fan c_usb978 c_usb1090 c_usbfan c_pigtail978 c_pigtail1090 c_microusb c_ethernet; do
        echo "$p fit/$p.stl"
    done
} | run_exports

echo "== fit"
"$PY" "$CASE/tools/check_fit.py" "$WORK/fit"
cp "$WORK"/{body,lid,power_plate}.stl "$CASE/stl/"
"$PY" "$CASE/tools/make_3mf.py"

if [ "${1:-}" = "--render" ]; then
    echo "== renders"
    mkdir -p "$CASE/../docs/images"
    # One mesh per group and colour, so each colour gets its own material.
    {
        for c in 1b7a3d c0c4c8 222 9aa0a6 1f6fd1 f07d1a d4af37 8fa3b5 2b2b2b 444 b8bec4 333 \
            1a1a1a c98f7a 555 6b4a35 151515 8d949b 2f6b8a; do echo "guts colour/guts@$c.stl \\#$c"; done
        for c in d8c7a3 7a4a2b; do echo "c_fan colour/fan@$c.stl \\#$c"; done
        echo "c_hardware colour/hardware@8d949b.stl \\#8d949b"
    } | run_exports
    for p in body lid power_plate; do cp "$WORK/fit/raw_$p.stl" "$WORK/colour/$p@x.stl"; done
    "$BLENDER" -b --factory-startup -P "$CASE/tools/render.py" -- \
        "$WORK/colour" "$CASE/../docs/images" >"$WORK/render.log" 2>&1 || { tail -20 "$WORK/render.log" >&2; exit 1; }
fi
echo "== done"
