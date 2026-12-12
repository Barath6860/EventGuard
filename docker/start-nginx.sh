#!/bin/sh
set -eu
umask 077
EVENTGUARD_PROXY_TOKEN=$(cat /run/secrets/proxy_token)
case "$EVENTGUARD_PROXY_TOKEN" in
  ""|*[!0123456789abcdef]*) echo 'Invalid EventGuard gateway proof file.' >&2; exit 1 ;;
esac
if [ "${#EVENTGUARD_PROXY_TOKEN}" -ne 64 ]; then
  echo 'Invalid EventGuard gateway proof length.' >&2
  exit 1
fi
export EVENTGUARD_PROXY_TOKEN
envsubst '$EVENTGUARD_PROXY_TOKEN' </etc/nginx/eventguard.conf.template >/tmp/eventguard.conf
unset EVENTGUARD_PROXY_TOKEN
exec nginx -c /tmp/eventguard.conf -g 'daemon off;'
