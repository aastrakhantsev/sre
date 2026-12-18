#!/usr/bin/env bash
log="$1"
total=$(wc -l < "$log")
ok=$(grep -c '|200|' "$log")
err=$(grep -c '|000|' "$log")
five=$(grep -c '|50[0-9]|' "$log")
echo "total=$total ok=$ok errors=$err 5xx=$five"
echo "--- versions ---"
grep -o 'version=[^ ]*' "$log" | sort | uniq -c
echo "--- pods ---"
grep -o 'pod=[^ ]*' "$log" | sort | uniq -c