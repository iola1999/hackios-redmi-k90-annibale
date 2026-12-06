#!/bin/bash
# Convert raw screenshots and assemble up to 16 thumbnails per contact sheet.
set -e
shopt -s nullglob
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$1"
mkdir -p png thumbs
work=$(mktemp -d .sheets.XXXXXXXX)
trap 'rm -rf "$work"' EXIT

for raw in shot-*.raw; do
    base=${raw%.raw}
    "${2:-python3}" "$HERE/shotraw.py" to-png "$raw" "$work/full.png"
    if ! ffmpeg -v error -y -i "$work/full.png" \
        -vf "scale=231:-1,drawtext=text='${base#shot-}':x=4:y=4:fontsize=22:fontcolor=red:box=1" \
        "$work/thumb.png" 2>/dev/null; then
        ffmpeg -v error -y -i "$work/full.png" -vf 'scale=231:-1' "$work/thumb.png"
    fi
    mv "$work/full.png" "png/$base.png"
    mv "$work/thumb.png" "thumbs/$base.png"
    rm -f "$raw" "$raw.json"
done

thumbs=(thumbs/shot-*.png)
for ((offset=0; offset<${#thumbs[@]}; offset+=16)); do
    group=("${thumbs[@]:offset:16}")
    count=${#group[@]}
    sheet="sheet-$((offset / 16 + 1)).png"
    if ((count == 1)); then
        cp "${group[0]}" "$work/sheet.png"
    else
        inputs=()
        layout=""
        for ((i=0; i<count; i++)); do
            inputs+=(-i "${group[i]}")
            layout+="${layout:+|}$((i % 8 * 231))_$((i / 8 * 502))"
        done
        ffmpeg -v error -y "${inputs[@]}" -filter_complex \
            "xstack=inputs=$count:layout=$layout:fill=black" "$work/sheet.png"
    fi
    mv "$work/sheet.png" "$sheet"
    echo "$sheet"
done
