"""Authorization middleware — only allows configured chat_id."""

import functools
from collections.abc import Callable

import structlog
from telegram import Update
from telegram.ext import ContextTypes

import config

log = structlog.get_logger()


def authorized_only(func: Callable) -> Callable:
    """Decorator that rejects commands from unauthorized chats."""

    @functools.wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        if chat_id != config.AUTHORIZED_CHAT_ID:
            log.warning("unauthorized_access", chat_id=chat_id)
            await update.message.reply_text("Unauthorized.")
            return
        await func(update, context)

    return wrapper
