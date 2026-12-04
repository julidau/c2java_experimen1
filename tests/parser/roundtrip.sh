#!/bin/sh
# Round trip: preprocessed C file -> JSON AST -> C, must be byte-identical.  Usage: roundtrip.sh file.i
D=$(cd "$(dirname "$0")/../.." && pwd); T=$(mktemp)
"$D/cc2ast" "$1" > "$T" || exit 1
python3 "$D/ast2c.py" "$T" | cmp - "$1" && echo "OK $1 ($(wc -c < "$T") bytes json)"; rm -f "$T"
