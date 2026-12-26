#!/bin/sh
# PO-token server (sudhu container-er vitore, baire theke access nai)
node /opt/bgutil/server/build/main.js --port 4416 &
exec python3 server.py
