#!/usr/bin/env bash
set -euo pipefail

HOST="${1:-moscow}"
CONFIG="${2:-config.prod.json}"

ssh "$HOST" 'if id -u git-pusher >/dev/null 2>&1; then true; else sudo useradd --system --create-home --home-dir /var/lib/git-pusher --shell /usr/sbin/nologin git-pusher; fi'
ssh "$HOST" 'sudo mkdir -p /opt/git-pusher /etc/git-pusher /var/lib/git-pusher/repos'
ssh "$HOST" 'sudo install -d -m 700 -o git-pusher -g git-pusher /var/lib/git-pusher/.ssh'

scp git_pusher.py "$CONFIG" systemd/git-pusher.service systemd/git-pusher.timer "$HOST:/tmp/"

ssh "$HOST" "sudo mv /tmp/git_pusher.py /opt/git-pusher/git_pusher.py"
ssh "$HOST" "sudo mv /tmp/$(basename "$CONFIG") /etc/git-pusher/config.json"
ssh "$HOST" 'sudo mv /tmp/git-pusher.service /etc/systemd/system/git-pusher.service'
ssh "$HOST" 'sudo mv /tmp/git-pusher.timer /etc/systemd/system/git-pusher.timer'
ssh "$HOST" 'sudo chown -R git-pusher:git-pusher /var/lib/git-pusher /opt/git-pusher'
ssh "$HOST" 'sudo chown git-pusher:git-pusher /etc/git-pusher/config.json'
ssh "$HOST" 'sudo chmod 600 /etc/git-pusher/config.json'
ssh "$HOST" 'sudo chmod 755 /opt/git-pusher/git_pusher.py'
ssh "$HOST" 'sudo systemctl daemon-reload'
ssh "$HOST" 'sudo systemctl enable --now git-pusher.timer'
