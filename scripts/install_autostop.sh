#!/usr/bin/env bash
# Installs the idle auto-stop (scripts/idle_stop.sh, every minute) on the VM. For the on-demand
# AWS EC2 setup only; an always-free VM (Oracle) has no reason to stop. Safe to re-run.
#   ssh <host> 'sudo bash /srv/nepali_voice/scripts/install_autostop.sh [idle-minutes]'
# Remove with:
#   sudo systemctl disable --now nepali-voice-idle.timer
set -euo pipefail

IDLE_MINUTES="${1:-15}"
SCRIPT=/srv/nepali_voice/scripts/idle_stop.sh

[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
[ -f "$SCRIPT" ] || { echo "$SCRIPT is missing: run scripts/deploy_oracle.sh first" >&2; exit 1; }
[[ "$IDLE_MINUTES" =~ ^[1-9][0-9]*$ ]] || { echo "idle-minutes must be a positive integer" >&2; exit 2; }

cat > /etc/systemd/system/nepali-voice-idle.service <<EOF
[Unit]
Description=Power off the Nepali voice VM when idle (scripts/idle_stop.sh)

[Service]
Type=oneshot
Environment=IDLE_MINUTES=$IDLE_MINUTES
ExecStart=/bin/bash $SCRIPT
EOF

cat > /etc/systemd/system/nepali-voice-idle.timer <<'EOF'
[Unit]
Description=Check every minute whether the Nepali voice VM is idle

[Timer]
OnBootSec=1min
OnUnitActiveSec=1min
AccuracySec=10s

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now nepali-voice-idle.timer
echo "auto-stop after $IDLE_MINUTES idle minutes is on"
echo "watch it: journalctl -u nepali-voice-idle -f"
