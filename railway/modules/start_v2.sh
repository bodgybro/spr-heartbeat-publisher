#!/usr/bin/env bash
set -euo pipefail
unset SPR_B700_862B_TRIP_REV
export DEBIAN_FRONTEND=noninteractive
export TMPDIR=/data/tmp
mkdir -p /data/tmp /app
printf "%s%s%s%s%s%s" "$SPR_BUNDLE_1" "$SPR_BUNDLE_2" "$SPR_BUNDLE_3" "$SPR_BUNDLE_4" "$SPR_BUNDLE_5" "${SPR_BUNDLE_6%==}" | base64 -d > /data/tmp/spr-updater.tgz
tar -xzf /data/tmp/spr-updater.tgz -C /app
rm -f /data/tmp/spr-updater.tgz
test -f /data/railway-modules-v2/PREPARED
python /data/railway-modules-v2/install_v2.py install
chmod +x /app/start.sh
mkdir -p /app/novnc
cp -a /usr/share/novnc/. /app/novnc/
rm -f /data/browser-profile/SingletonLock /data/browser-profile/SingletonCookie /data/browser-profile/SingletonSocket 2>/dev/null || true
echo RAILWAY_V2_RESTART_NO_PATCHES
exec /app/start.sh
