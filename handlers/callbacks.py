"""Inline-button callbacks: bypass Cancel + language picker."""

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from i18n import LANGUAGES, resolve_lang, tr

log = logging.getLogger(__name__)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    data = query.data or ""
    lang = await resolve_lang(
        context.bot_data["db"], context.bot_data["lang_cache"], query.from_user
    )

    if data.startswith("cancel:"):
        await _handle_cancel(query, context, lang)
    elif data.startswith("lang:"):
        await _handle_lang(query, context)
    else:
        await query.answer()


async def _handle_cancel(query, context, lang: str) -> None:
    task_id = query.data.split(":", 1)[1]
    tasks = context.bot_data["tasks"]
    entry = tasks.get(task_id)

    if entry is None:
        await query.answer(tr(lang, "cancel_answer_late"))
        return

    user = query.from_user
    cfg = context.bot_data["config"]
    if user.id != entry["user_id"] and user.id not in cfg.admin_ids:
        await query.answer(tr(lang, "cancel_answer_not_yours"))
        return

    task = entry["task"]
    if task is not None and not task.done():
        task.cancel()
        log.info("bypass cancelled by user %s (%s)", user.id, entry["url"])
        await query.answer(tr(lang, "cancel_answer_done"))
    else:
        await query.answer(tr(lang, "cancel_answer_late"))


async def _handle_lang(query, context) -> None:
    new_lang = query.data.split(":", 1)[1]
    if new_lang not in LANGUAGES:
        await query.answer()
        return

    db = context.bot_data["db"]
    cache = context.bot_data["lang_cache"]
    await db.set_lang(query.from_user.id, new_lang)
    cache[query.from_user.id] = new_lang
    await query.answer()

    try:
        await query.edit_message_text(
            tr(new_lang, "lang_set", lang=LANGUAGES[new_lang]),
            parse_mode=ParseMode.HTML,
        )
    except Exception:  # noqa: BLE001 - message may be too old to edit
        pass
