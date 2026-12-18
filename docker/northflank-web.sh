#!/bin/sh
set -eu
umask 077
EVENTGUARD_PROXY_TOKEN=$(cat /run/secrets/proxy_token)
EVENTGUARD_DEMO_PROXY_TOKEN=$(cat /run/secrets/demo_proxy_token)
for value in "$EVENTGUARD_PROXY_TOKEN" "$EVENTGUARD_DEMO_PROXY_TOKEN"; do
    case "$value" in ""|*[!0123456789abcdef]*) exit 1 ;; esac
    if [ "${#value}" -ne 64 ]; then exit 1; fi
done
if [ "$EVENTGUARD_PROXY_TOKEN" = "$EVENTGUARD_DEMO_PROXY_TOKEN" ]; then exit 1; fi
# Cloudflare's public site token is optional and must be hexadecimal.
EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN=${EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN:-}
case "$EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN" in
    *[!0123456789abcdefABCDEF]*) EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN= ;;
esac
if [ "${#EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN}" -ne 32 ]; then
    EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN=
fi
export EVENTGUARD_PROXY_TOKEN EVENTGUARD_DEMO_PROXY_TOKEN EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN
envsubst '$EVENTGUARD_PROXY_TOKEN $EVENTGUARD_DEMO_PROXY_TOKEN $EVENTGUARD_CLOUDFLARE_ANALYTICS_TOKEN' </etc/nginx/eventguard.conf.template >/tmp/eventguard.conf
unset EVENTGUARD_PROXY_TOKEN EVENTGUARD_DEMO_PROXY_TOKEN value
exec nginx -c /tmp/eventguard.conf -g 'daemon off;'
