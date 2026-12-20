#!/usr/bin/env bash
# Нагрузка: логин + непрерывные покупки товара 3 через POST /api/orders.
# Используется чтобы гарантированно довести метрики до порога алертов.
set -euo pipefail

BASE="${1:-http://localhost:8080}"
INTERVAL="${2:-0.2}"   # пауза между покупками, сек

TOKEN=$(curl -s -X POST "$BASE/api/session" -H 'Content-Type: application/json' \
  -d '{"name":"loaduser"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')

echo "token=$TOKEN, интервал=$INTERVAL c, жми Ctrl+C чтобы остановить"

n=0
while true; do
  n=$((n+1))
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/api/orders" \
    -H 'Content-Type: application/json' \
    -H "X-Session-Token: $TOKEN" \
    -H 'X-User-Name: loaduser' \
    -d '{"items":[{"product_id":3,"quantity":1}]}')
  echo "req #$n -> HTTP $code"
  sleep "$INTERVAL"
done