#!/usr/bin/env bash
# Initial setup script for OpenClaw admin system.
# Run as root: bash /root/opencla/scripts/setup.sh

set -euo pipefail

BASE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
echo "=== OpenClaw Admin Setup ==="
echo "Base directory: $BASE_DIR"

# --- Docker ---
if ! command -v docker &>/dev/null; then
    echo "Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    systemctl enable --now docker
else
    echo "Docker already installed: $(docker --version)"
fi

# --- Docker Compose (v2 plugin) ---
if ! docker compose version &>/dev/null; then
    echo "Installing Docker Compose plugin..."
    apt-get update -qq && apt-get install -y -qq docker-compose-plugin
else
    echo "Docker Compose already installed: $(docker compose version)"
fi

# --- Python ---
if ! command -v python3 &>/dev/null; then
    echo "Installing Python 3..."
    apt-get update -qq && apt-get install -y -qq python3 python3-venv python3-pip
else
    echo "Python: $(python3 --version)"
fi

# --- Virtual environment ---
VENV="$BASE_DIR/.venv"
if [ ! -d "$VENV" ]; then
    echo "Creating Python virtual environment..."
    python3 -m venv "$VENV"
fi
source "$VENV/bin/activate"
pip install -q -r "$BASE_DIR/admin_bot/requirements.txt"
echo "Python dependencies installed."

# --- shared.env ---
if [ ! -f "$BASE_DIR/shared.env" ]; then
    echo ""
    echo "Creating shared.env — please provide your API keys:"
    read -rp "  OPENAI_API_KEY: " OPENAI_KEY
    read -rp "  ANTHROPIC_API_KEY: " ANTHROPIC_KEY
    read -rp "  Admin Telegram Bot Token (from @BotFather): " BOT_TOKEN
    read -rp "  Your Telegram User ID: " USER_ID

    cat > "$BASE_DIR/shared.env" <<EOF
OPENAI_API_KEY=$OPENAI_KEY
ANTHROPIC_API_KEY=$ANTHROPIC_KEY
ADMIN_BOT_TOKEN=$BOT_TOKEN
ADMIN_USER_ID=$USER_ID
EOF
    chmod 600 "$BASE_DIR/shared.env"
    echo "shared.env created."
else
    echo "shared.env already exists."
fi

# --- Git repo ---
cd "$BASE_DIR"
if [ ! -d .git ]; then
    git init
fi
git add -A
git diff --cached --quiet || git commit -m "Initial project setup"
echo "Git repo ready."

# --- Cron job ---
CRON_CMD="0 * * * * $BASE_DIR/scripts/hourly_commit.sh >> $BASE_DIR/scripts/cron.log 2>&1"
if ! crontab -l 2>/dev/null | grep -qF "hourly_commit.sh"; then
    (crontab -l 2>/dev/null; echo "$CRON_CMD") | crontab -
    echo "Hourly cron job installed."
else
    echo "Cron job already exists."
fi

# --- Systemd service ---
SERVICE_FILE="/etc/systemd/system/openclaw-admin.service"
cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=OpenClaw Admin Telegram Bot
After=network.target docker.service
Requires=docker.service

[Service]
Type=simple
WorkingDirectory=$BASE_DIR
EnvironmentFile=$BASE_DIR/shared.env
ExecStart=$VENV/bin/python -m admin_bot.bot
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable openclaw-admin
systemctl start openclaw-admin
echo "Admin bot systemd service started."

echo ""
echo "=== Setup complete ==="
echo "Admin bot is running. Send /help to your bot on Telegram."
echo "Access OpenClaw instances via SSH tunnel: ssh -L 18701:127.0.0.1:18701 yourserver"
