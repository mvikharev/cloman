#!/usr/bin/env bash
# Hourly cron job: sync configs from running instances, commit with Claude-summarized messages.
# Install: crontab -e → 0 * * * * /root/opencla/scripts/hourly_commit.sh >> /root/opencla/scripts/cron.log 2>&1

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"
INSTANCES_DIR="$BASE_DIR/instances"
CONFIGS_DIR="$BASE_DIR/configs"
VENV="$BASE_DIR/.venv"

# Load API keys for Claude summarization
if [ -f "$BASE_DIR/shared.env" ]; then
    set -a
    source "$BASE_DIR/shared.env"
    set +a
fi

cd "$BASE_DIR"

# Activate venv if present
if [ -d "$VENV" ]; then
    source "$VENV/bin/activate"
fi

ORIGINAL_BRANCH=$(git rev-parse --abbrev-ref HEAD)

# Iterate over instance branches
for branch in $(git branch --list 'instance/*' --format='%(refname:short)'); do
    instance_name="${branch#instance/}"
    echo "[$(date -Iseconds)] Processing instance: $instance_name"

    # Sync latest config from runtime to git-tracked dir
    src_config="$INSTANCES_DIR/$instance_name/workspace/config.yml"
    src_compose="$INSTANCES_DIR/$instance_name/docker-compose.yml"
    dst_dir="$CONFIGS_DIR/$instance_name"

    if [ ! -f "$src_config" ]; then
        echo "  Skipping $instance_name: no runtime config found"
        continue
    fi

    mkdir -p "$dst_dir"
    cp "$src_config" "$dst_dir/config.yml"
    [ -f "$src_compose" ] && cp "$src_compose" "$dst_dir/docker-compose.yml"

    # Switch to instance branch
    git checkout "$branch" 2>/dev/null

    # Stage changes
    git add "$dst_dir/" 2>/dev/null

    # Check for actual changes
    if git diff --cached --quiet; then
        echo "  No changes for $instance_name"
        git checkout "$ORIGINAL_BRANCH" 2>/dev/null
        continue
    fi

    # Get diff for Claude summarization
    DIFF=$(git diff --cached)

    # Generate commit message with Claude (pass diff via stdin to avoid shell injection)
    COMMIT_MSG=$(echo "$DIFF" | python3 -c "
import sys
sys.path.insert(0, '$BASE_DIR')
from admin_bot.git_manager import summarize_diff_with_claude
diff = sys.stdin.read()
print(summarize_diff_with_claude(diff))
" 2>/dev/null || echo "Hourly config sync for $instance_name")

    git commit -m "$COMMIT_MSG"
    echo "  Committed: $COMMIT_MSG"

    git checkout "$ORIGINAL_BRANCH" 2>/dev/null
done

echo "[$(date -Iseconds)] Hourly commit done."
