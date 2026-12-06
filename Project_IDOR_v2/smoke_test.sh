#!/bin/sh
set -eu

base="${1:-http://127.0.0.1:5008}"
jar="$(mktemp)"
name="check$(date +%s)"
trap 'rm -f "$jar"' EXIT

code="$(curl -sS -o /dev/null -w '%{http_code}' "$base/register")"
[ "$code" = "200" ] || { echo "register page: $code"; exit 1; }

code="$(curl -sS -o /dev/null -w '%{http_code}' -c "$jar" \
  --data-urlencode "name=$name" \
  --data-urlencode "password=checkpass123" \
  --data-urlencode "note=private-note" \
  "$base/register")"
[ "$code" = "303" ] || { echo "registration: $code"; exit 1; }

curl -sS -b "$jar" "$base/hall" | grep -q 'Коридор' || { echo "hall failed"; exit 1; }

echo "OK: registration and corridor"
