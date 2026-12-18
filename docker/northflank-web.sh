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
# Analytics is optional and accepts only a public GoatCounter DNS label.
EVENTGUARD_GOATCOUNTER_SITE=${EVENTGUARD_GOATCOUNTER_SITE:-}
case "$EVENTGUARD_GOATCOUNTER_SITE" in
    "") ;;
    -*|*-|*[!a-z0-9-]*) EVENTGUARD_GOATCOUNTER_SITE= ;;
esac
if [ "${#EVENTGUARD_GOATCOUNTER_SITE}" -gt 63 ]; then
    EVENTGUARD_GOATCOUNTER_SITE=
fi
export EVENTGUARD_PROXY_TOKEN EVENTGUARD_DEMO_PROXY_TOKEN EVENTGUARD_GOATCOUNTER_SITE
envsubst '$EVENTGUARD_PROXY_TOKEN $EVENTGUARD_DEMO_PROXY_TOKEN $EVENTGUARD_GOATCOUNTER_SITE' </etc/nginx/eventguard.conf.template >/tmp/eventguard.conf
unset EVENTGUARD_PROXY_TOKEN EVENTGUARD_DEMO_PROXY_TOKEN value
exec nginx -c /tmp/eventguard.conf -g 'daemon off;'
