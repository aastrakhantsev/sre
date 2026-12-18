#!/usr/bin/env bash
url="${1:-http://localhost:30080}"
seconds="${2:-30}"
out="${3:-load.log}"
end=$((SECONDS + seconds))
while [ $SECONDS -lt $end ]; do
  resp=$(curl -s -m 1 -w '|%{http_code}' "$url")
  body="${resp%|*}"
  body="${body%$'\n'}"
  code="${resp##*|}"
  printf '%s|%s|%s\n' "$(date +%s)" "$code" "$body" >> "$out"
done