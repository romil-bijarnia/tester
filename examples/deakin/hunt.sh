#!/usr/bin/env bash
# Find live StarRez origins. Appends verified addresses, one per line.
#   OUT=hunt2.txt RANGES="20.46" PAR=400 ./hunt.sh
set -uo pipefail
cd "$(dirname "$0")"

H=deakin.starrezhousing.com
OUT="${OUT:-hunt2.txt}"
RANGES="${RANGES:-20.41 20.42 20.43 20.44 20.45 20.46 20.47}"
PAR="${PAR:-400}"
TO="${TO:-3}"

[ -f "$OUT" ] || : > "$OUT"

for p in $RANGES; do
  echo "== 20.$p"
  seq 0 65535 \
  | awk -v o="$p" '{printf "20.%d.%d.%d\n", o, int($1/256), $1%256}' \
  | xargs -P "$PAR" -I{} sh -c '
      l=$(curl -sk --resolve "'"$H"':443:{}" -o /dev/null -m '"$TO"' -D - \
        -H "X-Forwarded-For: 49.1.2.3" "https://'"$H"'/StarRezPortalX/" \
        | grep -i "^location:" | tr -d "\r")
      case "$l" in "location: /StarRezPortalX/"*) echo {} >> "'"$OUT"'";; esac
    ' >/dev/null 2>&1
  echo "   total $(grep -c . "$OUT" 2>/dev/null || echo 0)"
done
