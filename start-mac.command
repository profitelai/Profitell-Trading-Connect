#!/bin/bash
# Double-click to start Profitell Trading Connector on a Mac.
cd "$(dirname "$0")" || exit 1
if ! python3 -c "" >/dev/null 2>&1; then
  echo "Python 3 is needed. Install it from https://www.python.org/downloads/ and start this again."
else
  python3 -m profitell_connect
fi
echo
read -r -p "Press Enter to close."
