"""Core link handling: private-chat auto-detection, /bypass and /shorten.

v2: every message respects the user's language, every outcome increments
per-user counters, and long bypasses get a live Cancel button backed by an
asyncio task registry (see handlers/callbacks.py).

v3: daily quota gate — checked after the cache lookup (cache hits are free)
and consumed only on success. Admins and premium users bypass the gate.
"""

import asyncio
import html
import logging
import uuid

from telegram import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import ChatAction, ParseMode
from telegram.ext import ContextTypes

from i18n import resolve_lang, tr
from services.bypass_engine import BypassEngine, BypassError
from services.shortener import ShortenError, shorten
from utils.extended_sites import is_extended_shortener
from utils.linkutils import extract_urls, hostname

log = logging.getLogger(__name__)

LPM = LinkPreviewOptions(is_disabled=True)
MAX_CODE_DISPLAY = 700


# ----------------------------- small helpers -----------------------------

def _cfg(context):
    return context.bot_data["config"]


def _db(context):
    return context.bot_data["db"]


def _cache(context):
    return context.bot_data["cache"]


def _engine(context) -> BypassEngine:
    return context.bot_data["engine"]


def _quotas(context):
    return context.bot_data["quotas"]


async def _quota_gate(context, chat_id: int, user_id: int, lang: str,
                       kind: str) -> bool:
    """Return True when the user may start a new (uncached) operation.

    Also delivers the 'daily limit reached' message when blocked.
    """
    gate = await _quotas(context).check(user_id, kind)
    if gate["allowed"]:
        return True
    await _db(context).stat_incr("quota_denied")
    try:
        await context.bot.send_message(
            chat_id,
            tr(lang, "quota_exceeded",
               kind=tr(lang, f"quota_kind_{kind}"),
               used=gate["used"], limit=gate["limit"],
               reset=gate["reset_text"]),
            parse_mode=ParseMode.HTML,
            link_preview_options=LPM,
        )
    except Exception:  # noqa: BLE001
        pass
    return False


async def _lang(update: Update, context) -> str:
    db = context.bot_data["db"]
    cache = context.bot_data["lang_cache"]
    return await resolve_lang(db, cache, update.effective_user)


def _trim_for_display(text: str, limit: int = MAX_CODE_DISPLAY) -> str:
    if len(text) <= limit:
        return text
    keep = limit // 2 - 15
    hidden = len(text) - 2 * keep
    return f"{text[:keep]}\n… [{hidden} chars hidden] …\n{text[-keep:]}"


def _copy_button(lang: str, url: str) -> InlineKeyboardMarkup:
    try:
        button = InlineKeyboardButton(
            text=tr(lang, "btn_copy"), copy_text=CopyTextButton(text=url)
        )
    except Exception:  # very old PTB -> fall back to an open button
        button = InlineKeyboardButton(text="Open", url=url)
    return InlineKeyboardMarkup([[button]])


async def _typing(context, chat_id: int) -> None:
    try:
        await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
    except Exception:  # noqa: BLE001
        pass


async def _send_or_edit(message_or_none, context, chat_id: int,
                        text: str, **kwargs) -> None:
    """Edit the status message if possible, otherwise send a new one."""
    if message_or_none is not None:
        try:
            await message_or_none.edit_text(text, **kwargs)
            return
        except Exception:  # noqa: BLE001 - fall through to a fresh message
            pass
    await context.bot.send_message(chat_id, text, **kwargs)


async def _gate(update: Update, context, lang: str) -> bool:
    """Anti-spam gate; admins always pass. Returns True when allowed."""
    user = update.effective_user
    cfg = _cfg(context)
    if user and user.id in cfg.admin_ids:
        return True
    limiter = context.bot_data["limiter"]
    allowed, wait, warn = limiter.check(user.id if user else 0)
    if not allowed:
        if warn:
            try:
                await update.effective_message.reply_text(
                    tr(lang, "slow_down", wait=wait)
                )
            except Exception:  # noqa: BLE001
                pass
        return False
    return True


# ------------------------------ bypass flow ------------------------------

_REASON_KEYS = {
    "unsupported": "reason_unsupported",
    "unreachable": "reason_unreachable",
    "failed": "reason_failed",
    "timeout": "reason_timeout",
    "needs_credentials": "reason_credentials",
    "unavailable": "reason_unavailable",
    "unsafe_url": "reason_unsafe",
    "cloudflare": "reason_cloudflare",
    "cloudflare_cooldown": "reason_cf_cooldown",
    "resolver_failed": "reason_failed",
}


async def _run_bypass(context, chat_id: int, user_id: int, url: str,
                      lang: str) -> None:
    db, cache, engine, cfg = (
        _db(context), _cache(context), _engine(context), _cfg(context)
    )
    host = hostname(url) or url

    cached = await cache.get(url)
    if cached:
        await db.stat_incr("cache_hit")
        await db.user_incr(user_id, "cache_hits")
        await _send_bypass_result(context, chat_id, lang, host, cached,
                                  from_cache=True)
        return

    await db.stat_incr("cache_miss")

    # v3: daily quota — only real (uncached) work is gated.
    if not await _quota_gate(context, chat_id, user_id, lang, "bypass"):
        return

    # Long-running: show a live status message with a Cancel button that is
    # wired to the asyncio task via a short registry id.
    task_id = uuid.uuid4().hex[:12]
    status = None
    try:
        status = await context.bot.send_message(
            chat_id,
            tr(lang, "bypassing", host=html.escape(host),
               secs=cfg.bypass_timeout_seconds),
            parse_mode=ParseMode.HTML,
            link_preview_options=LPM,
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    tr(lang, "btn_cancel"), callback_data=f"cancel:{task_id}"
                )
            ]]),
        )
    except Exception:  # noqa: BLE001
        await _typing(context, chat_id)

    task = asyncio.create_task(engine.bypass(url))
    context.bot_data["tasks"][task_id] = {
        "task": task, "user_id": user_id, "chat_id": chat_id, "url": url,
    }
    try:
        direct = await task
    except asyncio.CancelledError:
        await db.stat_incr("cancelled_total")
        await _send_or_edit(
            status, context, chat_id, tr(lang, "cancelled"),
            parse_mode=ParseMode.HTML, link_preview_options=LPM,
        )
        return
    except BypassError as exc:
        await db.stat_incr("failed")
        await db.user_incr(user_id, "failed_count")
        if exc.reason.startswith("cloudflare"):
            await db.stat_incr("cf_challenges")
        log.warning("bypass failed for %s: %s (%s)", url, exc.reason, exc.detail)
        reason = tr(lang, _REASON_KEYS.get(exc.reason, "reason_failed"))
        await _send_or_edit(
            status, context, chat_id,
            tr(lang, "bypass_fail", host=html.escape(host), reason=reason),
            parse_mode=ParseMode.HTML, link_preview_options=LPM,
        )
        return
    finally:
        context.bot_data["tasks"].pop(task_id, None)

    await cache.put(url, direct, kind="bypass")
    await db.stat_incr("bypass_total")
    await db.user_incr(user_id, "bypass_count")
    await _quotas(context).consume(user_id, "bypass")
    await _send_bypass_result(context, chat_id, lang, host, direct,
                              from_cache=False, status=status)


async def _send_bypass_result(context, chat_id: int, lang: str, host: str,
                              direct: str, from_cache: bool,
                              status=None) -> None:
    text = tr(
        lang, "bypass_ok",
        cache=tr(lang, "cache_tag") if from_cache else "",
        link=html.escape(_trim_for_display(direct)),
        host=html.escape(host),
    )
    await _send_or_edit(
        status, context, chat_id, text,
        parse_mode=ParseMode.HTML,
        link_preview_options=LPM,
        reply_markup=_copy_button(lang, direct),
    )


# ----------------------------- shorten flow ------------------------------

async def _run_shorten(context, chat_id: int, user_id: int, url: str,
                       alias: str | None, lang: str) -> None:
    db, cache = _db(context), _cache(context)
    host = hostname(url) or url

    cache_key = f"shorten::{url}"
    if not alias:  # a cached random shorturl is fine; custom aliases skip cache
        cached = await cache.get(cache_key)
        if cached:
            await db.stat_incr("cache_hit")
            await db.user_incr(user_id, "cache_hits")
            await _send_shorten_result(context, chat_id, lang, host, url,
                                       cached, from_cache=True)
            return

    # v3: daily quota — only real (uncached) work is gated.
    if not await _quota_gate(context, chat_id, user_id, lang, "shorten"):
        return

    try:
        short = await shorten(url, alias)
    except ShortenError as exc:
        await db.stat_incr("failed")
        await db.user_incr(user_id, "failed_count")
        log.warning("shorten failed for %s: %s", url, exc)
        await context.bot.send_message(
            chat_id,
            tr(lang, "shorten_fail", host=html.escape(host),
               reason=html.escape(str(exc))),
            parse_mode=ParseMode.HTML,
            link_preview_options=LPM,
        )
        return

    if not alias:
        await cache.put(cache_key, short, kind="shorten")
    await db.stat_incr("shorten_total")
    await db.user_incr(user_id, "shorten_count")
    await _quotas(context).consume(user_id, "shorten")
    await _send_shorten_result(context, chat_id, lang, host, url, short,
                               from_cache=False)


async def _send_shorten_result(context, chat_id: int, lang: str, host: str,
                               original: str, short: str,
                               from_cache: bool) -> None:
    text = tr(
        lang, "shorten_ok",
        cache=tr(lang, "cache_tag") if from_cache else "",
        link=html.escape(short),
        host=html.escape(host),
        chars=len(original),
    )
    await context.bot.send_message(
        chat_id, text,
        parse_mode=ParseMode.HTML,
        link_preview_options=LPM,
        reply_markup=_copy_button(lang, short),
    )


# ------------------------------- handlers --------------------------------

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Private chats: auto-detect links. Bypassable -> bypass; long -> shorten."""
    message = update.effective_message
    user = update.effective_user
    if message is None or (user and user.is_bot):
        return

    lang = await _lang(update, context)

    if not await _gate(update, context, lang):
        return
    await context.bot_data["users"].register(user)

    text = message.text or message.caption or ""
    cfg = _cfg(context)
    engine = _engine(context)

    urls = extract_urls(text)[: cfg.max_links_per_message]
    for url in urls:
        if engine.is_bypassable(url) or is_extended_shortener(url):
            await _run_bypass(context, message.chat_id, user.id, url, lang)
        elif len(url) >= cfg.min_shorten_length:
            await _run_shorten(context, message.chat_id, user.id, url,
                               None, lang)
        # short plain URL: nothing to do, stay silent


def _target_url(update: Update, context) -> str | None:
    """First URL from the command args, or from the replied-to message."""
    message = update.effective_message
    if context.args:
        text = " ".join(context.args)
    elif message and message.reply_to_message:
        replied = message.reply_to_message
        text = replied.text or replied.caption or ""
    else:
        text = ""
    urls = extract_urls(text)
    return urls[0] if urls else None


async def cmd_bypass(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Force a bypass — works in private chats and groups."""
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None:
        return

    lang = await _lang(update, context)

    if not await _gate(update, context, lang):
        return
    await context.bot_data["users"].register(user)

    url = _target_url(update, context)
    if not url:
        await message.reply_text(
            tr(lang, "usage_bypass"),
            parse_mode=ParseMode.HTML,
            link_preview_options=LPM,
        )
        return

    engine = _engine(context)
    if not (engine.is_bypassable(url) or is_extended_shortener(url)):
        host = hostname(url) or url
        await message.reply_text(
            tr(lang, "not_shortener", host=html.escape(host)),
            parse_mode=ParseMode.HTML,
            link_preview_options=LPM,
        )
    await _run_bypass(context, message.chat_id, user.id, url, lang)


async def cmd_shorten(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Force a shorten: /shorten <url> [custom-alias]."""
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None:
        return

    lang = await _lang(update, context)

    if not await _gate(update, context, lang):
        return
    await context.bot_data["users"].register(user)

    args = list(context.args or [])
    if not args and message.reply_to_message:
        replied = message.reply_to_message
        args_text = replied.text or replied.caption or ""
    else:
        args_text = " ".join(args)

    urls = extract_urls(args_text)
    if not urls:
        await message.reply_text(
            tr(lang, "usage_shorten"),
            parse_mode=ParseMode.HTML,
            link_preview_options=LPM,
        )
        return

    url = urls[0]
    alias = None
    if args:
        tail = [token for token in args if token not in url]
        if tail and not extract_urls(" ".join(tail)):
            alias = tail[-1]

    await _run_shorten(context, message.chat_id, user.id, url, alias, lang)
