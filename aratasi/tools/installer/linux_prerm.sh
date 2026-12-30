#!/bin/sh
# Before aratasi is removed or updated: what Python wrote beside its scripts, if somebody ran it as root, is in no list of the package.
set -e
if [ -d /opt/aratasi ]; then find /opt/aratasi -type d -name __pycache__ -prune -exec rm -rf {} +; fi
