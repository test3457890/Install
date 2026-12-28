#!/bin/sh
# Runs inside a fresh container. Adds only a virtual display and certificates, then drives the packaged installer.
set -e
if command -v dnf >/dev/null; then
  dnf install -y -q xorg-x11-server-Xvfb ca-certificates tar gzip >/dev/null 2>&1
else
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq xvfb ca-certificates >/dev/null 2>&1
fi
if command -v python3 >/dev/null; then echo "Note: this image includes Python."; fi
tar -C /opt -xzf /release/*.tar.gz
Xvfb :9 -screen 0 1280x900x24 >/dev/null 2>&1 &
sleep 2
result=0
DISPLAY=:9 timeout 400 /opt/Portfolio-Install/Portfolio-Install --self-test /tmp/self-test.json || result=$?
cat /tmp/self-test.json
. /etc/os-release
echo "$PRETTY_NAME: exit $result"
exit $result
