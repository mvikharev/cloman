"""Telegram admin bot for managing OpenClaw instances."""

import functools
import logging
import os

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

from . import config_manager, instance_manager

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

ADMIN_USER_ID = int(os.environ["ADMIN_USER_ID"])


def admin_only(func):
    """Decorator to restrict commands to the admin user."""
    @functools.wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_USER_ID:
            await update.message.reply_text("Unauthorized.")
            return
        return await func(update, context)
    return wrapper


@admin_only
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "OpenClaw Admin Bot\n\n"
        "/create <name> <telegram_token> [model] — Create instance\n"
        "/start <name> — Start instance\n"
        "/stop <name> — Stop instance\n"
        "/restart <name> — Restart instance\n"
        "/remove <name> — Remove instance\n"
        "/status [name] — Show status\n"
        "/logs <name> [lines] — Show logs\n"
        "/list — List all instances\n"
        "/config <name> — Show current config\n"
        "/setmodel <name> <model> — Change LLM model\n"
    )
    await update.message.reply_text(text)


@admin_only
async def cmd_create(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("Usage: /create <name> <telegram_token> [model]")
        return

    name = args[0]
    token = args[1]
    model = args[2] if len(args) > 2 else "claude-sonnet-4-6"

    try:
        info = instance_manager.create(name, token, default_model=model)
        await update.message.reply_text(
            f"Instance '{name}' created.\n"
            f"Port: 127.0.0.1:{info['port']}\n"
            f"Model: {info['default_model']}\n\n"
            f"Use /start {name} to launch it."
        )
    except ValueError as e:
        await update.message.reply_text(f"Error: {e}")
    except Exception as e:
        logger.exception("Failed to create instance")
        await update.message.reply_text(f"Failed: {e}")


@admin_only
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /start <name>")
        return
    msg = instance_manager.start(context.args[0])
    await update.message.reply_text(msg)


@admin_only
async def cmd_stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /stop <name>")
        return
    msg = instance_manager.stop(context.args[0])
    await update.message.reply_text(msg)


@admin_only
async def cmd_restart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /restart <name>")
        return
    msg = instance_manager.restart(context.args[0])
    await update.message.reply_text(msg)


@admin_only
async def cmd_remove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /remove <name>")
        return

    name = context.args[0]
    # Confirmation: require the command to be sent twice
    key = f"confirm_remove_{name}"
    if context.user_data.get(key):
        del context.user_data[key]
        msg = instance_manager.remove(name)
        await update.message.reply_text(msg)
    else:
        context.user_data[key] = True
        await update.message.reply_text(
            f"Are you sure you want to remove '{name}'?\n"
            f"Send /remove {name} again to confirm."
        )


@admin_only
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args:
        info = instance_manager.status(context.args[0])
        if "error" in info:
            await update.message.reply_text(info["error"])
            return
        lines = [f"Instance: {info['name']}"]
        lines.append(f"  Port: 127.0.0.1:{info.get('port', '?')}")
        lines.append(f"  Model: {info.get('default_model', '?')}")
        lines.append(f"  Registry: {info.get('status', '?')}")
        lines.append(f"  Container: {info.get('container_state', '?')}")
        if "container_status" in info:
            lines.append(f"  Details: {info['container_status']}")
        lines.append(f"  Created: {info.get('created_at', '?')}")
        await update.message.reply_text("\n".join(lines))
    else:
        # Show all
        instances = instance_manager.list_all()
        if not instances:
            await update.message.reply_text("No instances configured.")
            return
        lines = ["All instances:\n"]
        for inst in instances:
            live = "LIVE" if inst["live"] else "DOWN"
            lines.append(
                f"  {inst['name']} — :{inst['port']} "
                f"[{live}] model={inst['model']}"
            )
        await update.message.reply_text("\n".join(lines))


@admin_only
async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    instances = instance_manager.list_all()
    if not instances:
        await update.message.reply_text("No instances configured.")
        return
    lines = []
    for inst in instances:
        live = "LIVE" if inst["live"] else "DOWN"
        lines.append(f"{inst['name']} — :{inst['port']} [{live}] {inst['model']}")
    await update.message.reply_text("\n".join(lines))


@admin_only
async def cmd_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /logs <name> [lines]")
        return
    name = context.args[0]
    num_lines = int(context.args[1]) if len(context.args) > 1 else 50
    output = instance_manager.logs(name, num_lines)
    # Telegram message limit is 4096 chars
    if len(output) > 4000:
        output = output[-4000:]
    await update.message.reply_text(f"```\n{output}\n```", parse_mode="Markdown")


@admin_only
async def cmd_config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /config <name>")
        return

    name = context.args[0]
    config_file = config_manager.INSTANCES_DIR / name / "workspace" / "config.yml"
    if not config_file.exists():
        await update.message.reply_text(f"No config found for instance '{name}'.")
        return

    content = config_file.read_text()
    if len(content) > 3900:
        content = content[:3900] + "\n... (truncated)"
    await update.message.reply_text(f"```yaml\n{content}\n```", parse_mode="Markdown")


@admin_only
async def cmd_setmodel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /setmodel <name> <model>")
        return

    name = context.args[0]
    model = context.args[1]

    try:
        config_manager.update_config_field(name, "agents.defaults.model", model)
        await update.message.reply_text(
            f"Model for '{name}' set to '{model}'.\n"
            f"Use /restart {name} to apply."
        )
    except FileNotFoundError as e:
        await update.message.reply_text(str(e))
    except Exception as e:
        logger.exception("Failed to set model")
        await update.message.reply_text(f"Failed: {e}")


def main():
    bot_token = os.environ["ADMIN_BOT_TOKEN"]

    app = Application.builder().token(bot_token).build()

    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("create", cmd_create))
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("stop", cmd_stop))
    app.add_handler(CommandHandler("restart", cmd_restart))
    app.add_handler(CommandHandler("remove", cmd_remove))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("logs", cmd_logs))
    app.add_handler(CommandHandler("config", cmd_config))
    app.add_handler(CommandHandler("setmodel", cmd_setmodel))

    logger.info("Admin bot starting (long polling, no public ports)...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
