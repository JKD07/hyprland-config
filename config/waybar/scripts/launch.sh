#!/bin/bash

set -euo pipefail

pids=$(hyprctl -j layers | jq -r '[.[] | .levels[][] | select(.namespace == "waybar") | .pid] | unique[]')
if [[ -z $pids ]]; then
    exec "${WAYBAR_BIN:-waybar}"
fi

mapfile -t pids <<< "$pids"
for pid in "${pids[@]}"; do
    [[ $pid =~ ^[1-9][0-9]*$ && $(<"/proc/$pid/comm") == waybar ]]
done
kill -USR2 -- "${pids[@]}"