"""FeedBot entry point — starts Telegram bot + FastAPI server."""

import asyncio
import sys
import threading

import structlog
import uvicorn
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram.error import Conflict, NetworkError
from telegram.ext import ApplicationBuilder, CommandHandler

import config
from bot.handlers import (
    cmd_append_title,
    cmd_delete_rule,
    cmd_description,
    cmd_disable,
    cmd_dryrun,
    cmd_enable,
    cmd_exclude,
    cmd_exclude_keyword,
    cmd_exclude_no_image,
    cmd_exclude_no_price,
    cmd_exclusions,
    cmd_help,
    cmd_history,
    cmd_include,
    cmd_missing,
    cmd_order,
    cmd_prepend_title,
    cmd_product,
    cmd_refresh,
    cmd_replace_desc,
    cmd_replace_title,
    cmd_reorder,
    cmd_rollback,
    cmd_rules,
    cmd_search,
    cmd_set_feed,
    cmd_start,
    cmd_stats,
    cmd_status,
    cmd_strip_html,
    cmd_title,
    cmd_validate,
)
from db.database import init_db
from db.models import get_config
from feed.processor import process_feed
from server.app import app as fastapi_app

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ]
)

log = structlog.get_logger()


def _start_server() -> None:
    """Run FastAPI server in a background thread."""
    uvicorn.run(fastapi_app, host=config.HOST, port=config.PORT, log_level="warning")


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    log.info("feedbot_starting", authorized_chat_id=config.AUTHORIZED_CHAT_ID)

    # Start FastAPI in background thread
    server_thread = threading.Thread(target=_start_server, daemon=True)
    server_thread.start()
    log.info("server_started", host=config.HOST, port=config.PORT)

    async def scheduled_refresh() -> None:
        """Called by APScheduler — refresh feed if URL is configured."""
        source_url = config.SOURCE_FEED_URL or await get_config("source_feed_url")
        if not source_url:
            log.info("scheduler_skip_no_url")
            return
        log.info("scheduler_refresh_start")
        try:
            result = await process_feed(dry_run=False)
            log.info(
                "scheduler_refresh_done",
                count_in=result["product_count_in"],
                count_out=result["product_count_out"],
                duration_ms=result["duration_ms"],
            )
        except Exception as e:
            log.error("scheduler_refresh_failed", error=str(e))

    async def post_init(application) -> None:
        await init_db()
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            scheduled_refresh,
            trigger="interval",
            hours=config.REFRESH_INTERVAL_HOURS,
            id="feed_refresh",
        )
        scheduler.start()
        log.info("scheduler_started", interval_hours=config.REFRESH_INTERVAL_HOURS)

    # Build and start Telegram bot
    app = ApplicationBuilder().token(config.TELEGRAM_BOT_TOKEN).post_init(post_init).build()

    handlers = [
        ("start", cmd_start),
        ("help", cmd_help),
        ("set_feed", cmd_set_feed),
        ("refresh", cmd_refresh),
        ("status", cmd_status),
        ("stats", cmd_stats),
        ("validate", cmd_validate),
        ("dryrun", cmd_dryrun),
        ("rollback", cmd_rollback),
        ("history", cmd_history),
        ("title", cmd_title),
        ("replace_title", cmd_replace_title),
        ("prepend_title", cmd_prepend_title),
        ("append_title", cmd_append_title),
        ("description", cmd_description),
        ("replace_desc", cmd_replace_desc),
        ("strip_html", cmd_strip_html),
        ("exclude", cmd_exclude),
        ("exclude_keyword", cmd_exclude_keyword),
        ("exclude_no_image", cmd_exclude_no_image),
        ("exclude_no_price", cmd_exclude_no_price),
        ("exclusions", cmd_exclusions),
        ("include", cmd_include),
        ("product", cmd_product),
        ("missing", cmd_missing),
        ("search", cmd_search),
        ("rules", cmd_rules),
        ("disable", cmd_disable),
        ("enable", cmd_enable),
        ("delete_rule", cmd_delete_rule),
        ("order", cmd_order),
        ("reorder", cmd_reorder),
    ]
    for command, handler in handlers:
        app.add_handler(CommandHandler(command, handler))

    async def error_handler(update, context) -> None:
        err = context.error
        if isinstance(err, Conflict):
            log.warning("bot_conflict_another_instance_running")
        elif isinstance(err, NetworkError):
            log.warning("bot_network_error", error=str(err))
        else:
            log.error("bot_error", error=str(err))

    app.add_error_handler(error_handler)

    log.info("bot_polling")
    app.run_polling(stop_signals=None)


if __name__ == "__main__":
    main()
