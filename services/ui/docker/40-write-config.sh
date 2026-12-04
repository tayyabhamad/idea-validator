#!/bin/sh
# Runs from /docker-entrypoint.d before nginx starts. Writes the runtime configuration the
# page loads as /config.js. Written to /tmp so it works as any user and on a read-only root.
set -eu

API_BASE_URL="${API_BASE_URL:-/api}"

# The value is placed inside a JavaScript string, so accept only plain URL characters:
# no quotes, spaces, backslashes or brackets. (For an IPv6 address use a host name.)
case "$API_BASE_URL" in
  *[!A-Za-z0-9:/._~%@?\&=+-]*)
    echo "40-write-config.sh: API_BASE_URL may hold only letters, digits and : / . _ ~ % @ ? & = + -" >&2
    exit 1
    ;;
esac

printf 'window.__CONFIG__ = { API_BASE_URL: "%s" };\n' "$API_BASE_URL" > /tmp/config.js
echo "40-write-config.sh: wrote /config.js with API_BASE_URL=$API_BASE_URL"
