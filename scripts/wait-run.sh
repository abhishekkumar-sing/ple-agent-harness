#!/bin/bash
# Waits until the run-e0.sh job named $1 has exited, by the PID it records in runs/.locks/.
# Usage: bash scripts/wait-run.sh <run name>; returns at once if the run is not running.
cd "$(dirname "$0")/.."
pid_file="runs/.locks/$1.pid"
while [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null; do sleep 30; done
