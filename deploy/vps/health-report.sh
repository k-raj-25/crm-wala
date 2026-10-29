#!/usr/bin/env bash
# Daily check (cron, 9:30): prints a warning line when disk passes 80%, swap is in real use, or a container isn't running.
# Grep health.log for WARN. Heavy daytime swap is the sign to move to the 4 GB plan.
set -uo pipefail
cd "$(dirname "$0")" || exit 1
disk=$(df --output=pcent / | tail -1 | tr -dc 0-9)
swap=$(free -m | awk '/Swap/ {print $3}')
mem=$(free -m | awk '/Mem/ {print $3"/"$2" MB"}')
down=$(docker compose ps --services --status running | sort | comm -13 - <(printf '%s\n' admin api beat caddy postgres redis web worker))
echo "$(date '+%F %T') disk ${disk}% · ram $mem · swap ${swap} MB"
[ "$disk" -gt 80 ] && echo "WARN disk is ${disk}% full"
[ "$swap" -gt 300 ] && echo "WARN ${swap} MB of swap in use: consider the 4 GB plan"
[ -n "$down" ] && echo "WARN not running: $down"
exit 0
