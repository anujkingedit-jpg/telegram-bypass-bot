"""Admin commands: /stats, /health, /update, /broadcast, /purgecache,
/setquota and /setpremium."""

import asyncio
import html
import logging
import time

from telegram import LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, RetryAfter
from telegram.ext import ContextTypes

from i18n import resolve_lang, tr
from services import updater

log = logging.getLogger(__name__)

LPM = LinkPreviewOptions(is_disabled=True)


def _is_admin(context, user_id: int | None) -> bool:
    return bool(user_id and user_id in context.bot_data["config"].admin_ids)


async def _admin_gate(update: Update, context) -> tuple:
    """Returns (is_admin, lang)."""
    user = update.effective_user
    if not _is_admin(context, user.id if user else None):
        return False, context.bot_data["config"].default_lang
    lang = await resolve_lang(
        context.bot_data["db"], context.bot_data["lang_cache"], user
    )
    return True, lang


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    is_admin, lang = await _admin_gate(update, context)
    if not is_admin:
        await update.effective_message.reply_text(tr(lang, "admin_only"))
        return

    db = context.bot_data["db"]
    cache = context.bot_data["cache"]
    store = context.bot_data["users"]
    stats = await db.stats_all()
    users = await store.total()
    blocked = await store.blocked()
    entries = await cache.size()

    monitor = context.bot_data["health"]
    health = monitor.last_report["overall"] if monitor.last_report else "unknown"

    uptime = int(time.time() - context.bot_data.get("started_at", time.time()))
    hours, rem = divmod(uptime, 3600)
    minutes = rem // 60

    text = tr(
        lang, "stats",
        users=users, blocked=blocked,
        bypass=stats.get("bypass_total", 0),
        shorten=stats.get("shorten_total", 0),
        cache_hit=stats.get("cache_hit", 0),
        cache_miss=stats.get("cache_miss", 0),
        cancelled=stats.get("cancelled_total", 0),
        denied=stats.get("quota_denied", 0),
        entries=entries,
        health=health,
        uptime=f"{hours}h {minutes}m",
    )
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, link_preview_options=LPM
    )


async def cmd_health(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    is_admin, lang = await _admin_gate(update, context)
    if not is_admin:
        await update.effective_message.reply_text(tr(lang, "admin_only"))
        return

    monitor = context.bot_data["health"]
    status_message = await update.effective_message.reply_text(
        tr(lang, "health_running")
    )
    report = await monitor.run_checks(deep=True)
    try:
        await status_message.edit_text(
            monitor.format_report(report, lang), parse_mode=ParseMode.HTML
        )
    except Exception:  # noqa: BLE001
        await update.effective_message.reply_text(
            monitor.format_report(report, lang), parse_mode=ParseMode.HTML
        )


async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin: /update to check, /update apply to install + restart."""
    is_admin, lang = await _admin_gate(update, context)
    if not is_admin:
        await update.effective_message.reply_text(tr(lang, "admin_only"))
        return

    message = update.effective_message
    arg = (context.args[0].lower() if context.args else "")
    db = context.bot_data["db"]

    if arg in ("apply", "install", "force"):
        updates = await updater.check_updates()
        outdated = [u for u in updates if u["outdated"]]
        ok, log_tail = await updater.apply_updates()
        if not ok:
            await message.reply_text(
                tr(lang, "update_failed", err=html.escape(log_tail[-400:])),
                parse_mode=ParseMode.HTML,
            )
            return
        pkgs = "".join(
            tr(lang, "update_row", pkg=u["pkg"], installed=u["installed"],
               latest=u["latest"]) for u in outdated
        ) or tr(lang, "update_ok")
        await message.reply_text(
            tr(lang, "update_applied", pkgs=pkgs),
            parse_mode=ParseMode.HTML,
        )
        await updater.graceful_restart(db)
        return

    updates = await updater.check_updates()
    outdated = [u for u in updates if u["outdated"]]
    if not outdated:
        await message.reply_text(tr(lang, "update_ok"))
        return
    rows = "".join(
        tr(lang, "update_row", pkg=u["pkg"], installed=u["installed"],
           latest=u["latest"]) for u in outdated
    )
    await message.reply_text(
        tr(lang, "update_header", rows=rows) + tr(lang, "update_hint"),
        parse_mode=ParseMode.HTML,
    )


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin: /broadcast <text> or reply to any message with /broadcast."""
    is_admin, lang = await _admin_gate(update, context)
    message = update.effective_message
    if not is_admin:
        await message.reply_text(tr(lang, "admin_only"))
        return

    payload = " ".join(context.args).strip() if context.args else ""
    replied = message.reply_to_message
    use_copy = bool(replied and (replied.text or replied.caption or
                                 replied.photo or replied.video))
    if not payload and not use_copy:
        await message.reply_text(
            tr(lang, "usage_broadcast"), parse_mode=ParseMode.HTML
        )
        return

    store = context.bot_data["users"]
    user_ids = await store.all_ids()
    status = await message.reply_text(
        tr(lang, "broadcast_started", count=len(user_ids))
    )

    sent = failed = blocked_count = 0

    async def _send_one(chat_id: int) -> None:
        if use_copy:
            await context.bot.copy_message(
                chat_id=chat_id,
                from_chat_id=replied.chat_id,
                message_id=replied.message_id,
            )
        else:
            await context.bot.send_message(chat_id, payload)

    for chat_id in user_ids:
        try:
            await _send_one(chat_id)
            sent += 1
        except Forbidden:
            blocked_count += 1
            await store.mark_blocked(chat_id, True)
        except RetryAfter as exc:
            await asyncio.sleep(exc.retry_after + 0.5)
            try:
                await _send_one(chat_id)
                sent += 1
            except Exception:  # noqa: BLE001
                failed += 1
        except Exception as exc:  # noqa: BLE001
            failed += 1
            log.debug("broadcast to %s failed: %s", chat_id, exc)
        await asyncio.sleep(0.05)  # ~20 msg/s, below Telegram's flood limit

    try:
        await status.edit_text(
            tr(lang, "broadcast_done", sent=sent, blocked=blocked_count,
               failed=failed),
            parse_mode=ParseMode.HTML,
        )
    except Exception:  # noqa: BLE001
        log.info("broadcast done: sent=%s blocked=%s failed=%s",
                 sent, blocked_count, failed)


async def cmd_purgecache(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    is_admin, lang = await _admin_gate(update, context)
    if not is_admin:
        await update.effective_message.reply_text(tr(lang, "admin_only"))
        return

    cache = context.bot_data["cache"]
    removed = await cache.clear()
    await update.effective_message.reply_text(
        tr(lang, "purge_done", count=removed)
    )


_ON_WORDS = {"on", "yes", "true", "1", "enable", "add"}
_OFF_WORDS = {"off", "no", "false", "0", "disable", "remove"}


async def cmd_setquota(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin: /setquota <user_id> <bypass> <shorten> (0 = unlimited,
    'default' = fall back to the global limits)."""
    is_admin, lang = await _admin_gate(update, context)
    message = update.effective_message
    if not is_admin:
        await message.reply_text(tr(lang, "admin_only"))
        return

    args = [a for a in (context.args or []) if a]
    if len(args) < 2 or not args[0].isdigit():
        await message.reply_text(
            tr(lang, "usage_setquota"), parse_mode=ParseMode.HTML
        )
        return

    user_id = int(args[0])
    db = context.bot_data["db"]
    if await db.get_user(user_id) is None:
        await message.reply_text(
            tr(lang, "user_not_found", user=user_id),
            parse_mode=ParseMode.HTML,
        )
        return

    unlimited = tr(lang, "quota_unlimited")

    if args[1].lower() in ("default", "reset", "global"):
        await db.set_custom_quotas(user_id, None, None)
        await message.reply_text(
            tr(lang, "setquota_reset_done", user=user_id),
            parse_mode=ParseMode.HTML,
        )
        return

    if len(args) < 3 or not args[1].isdigit() or not args[2].isdigit():
        await message.reply_text(
            tr(lang, "usage_setquota"), parse_mode=ParseMode.HTML
        )
        return

    bypass_q, shorten_q = int(args[1]), int(args[2])
    await db.set_custom_quotas(user_id, bypass_q, shorten_q)
    await message.reply_text(
        tr(
            lang, "setquota_done", user=user_id,
            bypass=bypass_q or unlimited, shorten=shorten_q or unlimited,
        ),
        parse_mode=ParseMode.HTML,
    )


async def cmd_setpremium(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Admin: /setpremium <user_id> [on|off] — quota-exempt premium flag."""
    is_admin, lang = await _admin_gate(update, context)
    message = update.effective_message
    if not is_admin:
        await message.reply_text(tr(lang, "admin_only"))
        return

    args = [a for a in (context.args or []) if a]
    if not args or not args[0].isdigit():
        await message.reply_text(
            tr(lang, "usage_setpremium"), parse_mode=ParseMode.HTML
        )
        return

    user_id = int(args[0])
    mode = (args[1].lower() if len(args) > 1 else "on")

    db = context.bot_data["db"]
    if await db.get_user(user_id) is None:
        await message.reply_text(
            tr(lang, "user_not_found", user=user_id),
            parse_mode=ParseMode.HTML,
        )
        return

    if mode in _ON_WORDS:
        await db.set_premium(user_id, True)
        await message.reply_text(
            tr(lang, "setpremium_on", user=user_id),
            parse_mode=ParseMode.HTML,
        )
    elif mode in _OFF_WORDS:
        await db.set_premium(user_id, False)
        await message.reply_text(
            tr(lang, "setpremium_off", user=user_id),
            parse_mode=ParseMode.HTML,
        )
    else:
        await message.reply_text(
            tr(lang, "usage_setpremium"), parse_mode=ParseMode.HTML
        )
