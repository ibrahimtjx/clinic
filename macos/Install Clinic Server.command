#!/bin/bash
# Double-click to install or update the clinic server on this Mac (opens Terminal).
cd "$(dirname "$0")" && ./install.sh "$@"
echo; read -r -p "Press Enter to close this window." _
