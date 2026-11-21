#!/usr/bin/env bash
# One-time setup of a fresh Oracle Cloud VM (Ubuntu 24.04, arm64 Ampere A1 or amd64) for
# docker/compose.oracle.yml. Safe to re-run.
#   scp scripts/provision_oracle.sh ubuntu@<vm-ip>:
#   ssh ubuntu@<vm-ip> 'sudo bash provision_oracle.sh [deploy-user]'
# deploy-user defaults to the user who ran sudo (ubuntu on Oracle images).
#
# What it does: Docker Engine + compose plugin, opens 80/443 in the host firewall (Oracle images
# REJECT everything else in iptables), 4 GB swap, unattended security upgrades, and
# /srv/nepali_voice owned by the deploy user. The VCN security list is separate (see the end).
set -euo pipefail

APP_DIR=/srv/nepali_voice
SWAPFILE=/swapfile
SWAP_SIZE=4G
RULES_V4=/etc/iptables/rules.v4

log() { printf '\n==> %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "run with sudo: sudo bash $0 [deploy-user]" >&2; exit 1; }
DEPLOY_USER="${1:-${SUDO_USER:-ubuntu}}"
# shellcheck disable=SC1091
. /etc/os-release
[ "${ID:-}" = ubuntu ] || echo "WARNING: written for Ubuntu 24.04; this is ${PRETTY_NAME:-unknown}" >&2
echo "arch: $(dpkg --print-architecture), deploy user: $DEPLOY_USER"

export DEBIAN_FRONTEND=noninteractive

log "Base packages"
# iptables-persistent asks whether to save the current rules; we manage rules.v4 ourselves.
echo "iptables-persistent iptables-persistent/autosave_v4 boolean false" | debconf-set-selections
echo "iptables-persistent iptables-persistent/autosave_v6 boolean false" | debconf-set-selections
apt-get update -q
apt-get install -y -q ca-certificates curl gnupg git rsync \
  iptables-persistent netfilter-persistent unattended-upgrades

log "Docker Engine + compose plugin"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc]" \
    "https://download.docker.com/linux/ubuntu ${UBUNTU_CODENAME:-$VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
    docker-compose-plugin
fi
systemctl enable --now docker
docker --version
docker compose version

log "Deploy user"
if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  useradd -m -s /bin/bash "$DEPLOY_USER"
  # Let the same SSH key log in as the new user.
  if [ -n "${SUDO_USER:-}" ] && [ -f "/home/$SUDO_USER/.ssh/authorized_keys" ]; then
    install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/$DEPLOY_USER/.ssh"
    install -m 600 -o "$DEPLOY_USER" -g "$DEPLOY_USER" \
      "/home/$SUDO_USER/.ssh/authorized_keys" "/home/$DEPLOY_USER/.ssh/authorized_keys"
  fi
fi
usermod -aG docker "$DEPLOY_USER"

log "App directory $APP_DIR"
install -d -m 750 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$APP_DIR"

log "Firewall: allow 80/tcp, 443/tcp, 443/udp"
# Oracle's Ubuntu images end the INPUT chain with a REJECT rule, so ACCEPT rules must come
# before it. Edit the saved rules file instead of `netfilter-persistent save`: saving would also
# persist Docker's runtime chains, which Docker recreates itself at boot.
RULES=(
  "-A INPUT -p tcp -m state --state NEW -m tcp --dport 80 -j ACCEPT"
  "-A INPUT -p tcp -m state --state NEW -m tcp --dport 443 -j ACCEPT"
  "-A INPUT -p udp -m udp --dport 443 -j ACCEPT"
)
if [ -f "$RULES_V4" ] && grep -q '^-A INPUT .*-j REJECT' "$RULES_V4"; then
  for rule in "${RULES[@]}"; do
    if ! grep -qxF -- "$rule" "$RULES_V4"; then
      # Insert before the first INPUT REJECT line.
      awk -v r="$rule" '!done && /^-A INPUT .*-j REJECT/ { print r; done = 1 } { print }' \
        "$RULES_V4" > "$RULES_V4.tmp"
      cat "$RULES_V4.tmp" > "$RULES_V4" && rm -f "$RULES_V4.tmp"
    fi
  done
  echo "updated $RULES_V4"
else
  echo "no INPUT REJECT rule in $RULES_V4; nothing to persist"
fi
# Apply now (idempotent): put each rule right before the live REJECT rule, if there is one.
for rule in "${RULES[@]}"; do
  read -r -a spec <<<"${rule#-A INPUT }"
  if ! iptables -C INPUT "${spec[@]}" 2>/dev/null; then
    pos=$(iptables -L INPUT --line-numbers -n | awk '$2 == "REJECT" { print $1; exit }')
    if [ -n "$pos" ]; then
      iptables -I INPUT "$pos" "${spec[@]}"
    else
      iptables -A INPUT "${spec[@]}"
    fi
  fi
done
systemctl enable netfilter-persistent >/dev/null 2>&1 || true
iptables -L INPUT -n --line-numbers | sed -n '1,12p'

log "Swap ($SWAP_SIZE, safety net for the first image build)"
if ! swapon --show=NAME --noheadings | grep -qx "$SWAPFILE"; then
  [ -f "$SWAPFILE" ] || { fallocate -l "$SWAP_SIZE" "$SWAPFILE" && chmod 600 "$SWAPFILE" \
    && mkswap "$SWAPFILE" >/dev/null; }
  swapon "$SWAPFILE"
fi
grep -q "^$SWAPFILE " /etc/fstab || echo "$SWAPFILE none swap sw 0 0" >> /etc/fstab
echo "vm.swappiness=10" > /etc/sysctl.d/99-nepali-voice.conf
sysctl -q -p /etc/sysctl.d/99-nepali-voice.conf
swapon --show

log "Unattended security upgrades"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
systemctl enable --now unattended-upgrades >/dev/null

cat <<EOF

Done. Still to do by hand:
  1. Oracle console -> Networking -> Virtual cloud networks -> <your VCN> -> Security Lists ->
     Default Security List -> Add Ingress Rules: source 0.0.0.0/0, TCP, destination port 80;
     the same for TCP 443 (and optionally UDP 443 for HTTP/3).
  2. Point your hostname (web.public_domain) at this VM's public IP (DuckDNS), or use
     <ip-with-dashes>.sslip.io.
  3. Log out and back in as $DEPLOY_USER so the docker group applies, then from your PC run:
     scripts/deploy_oracle.sh $DEPLOY_USER@<vm-ip>
EOF
