"""/start, /help, /mystats, /top, /quota and /lang."""

import html
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from i18n import LANGUAGES, resolve_lang, tr

LPM = LinkPreviewOptions(is_disabled=True)


async def _lang(update: Update, context) -> str:
    return await resolve_lang(
        context.bot_data["db"], context.bot_data["lang_cache"],
        update.effective_user,
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    store = context.bot_data["users"]
    await store.register(user)

    lang = await _lang(update, context)
    name = html.escape((user.first_name if user else None) or "friend")
    await update.effective_message.reply_text(
        tr(lang, "start", name=name),
        parse_mode=ParseMode.HTML,
        link_preview_options=LPM,
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    store = context.bot_data["users"]
    await store.register(user)

    lang = await _lang(update, context)
    cfg = context.bot_data["config"]
    engine = context.bot_data["engine"]

    names = engine.supported_names()
    if names:
        shown = ", ".join(names[:40])
        more = f"\n… and {len(names) - 40} more" if len(names) > 40 else ""
        supported = f"<i>{len(names)} bypassers</i>\n{shown}{more}"
    else:
        supported = "<i>engine unavailable (PyBypass not installed)</i>"

    is_admin = bool(user and user.id in cfg.admin_ids)
    admin_section = tr(lang, "help_admin") if is_admin else ""

    await update.effective_message.reply_text(
        tr(
            lang, "help",
            min_len=cfg.min_shorten_length,
            ttl=cfg.cache_ttl_hours,
            cooldown=cfg.cooldown_seconds,
            dq=cfg.daily_bypass_quota or tr(lang, "quota_unlimited"),
            sq=cfg.daily_shorten_quota or tr(lang, "quota_unlimited"),
            langs=", ".join(LANGUAGES.values()),
            supported=supported,
            admin=admin_section,
        ),
        parse_mode=ParseMode.HTML,
        link_preview_options=LPM,
    )


async def cmd_mystats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None:
        return
    db = context.bot_data["db"]
    await context.bot_data["users"].register(user)
    lang = await _lang(update, context)

    row = await db.get_user(user.id)
    if row is None:
        await update.effective_message.reply_text(tr(lang, "error_generic"))
        return

    rank = await db.user_rank(user.id)
    total = await db.count_users()
    since = datetime.fromtimestamp(int(row["joined_at"])).strftime("%Y-%m-%d")

    await update.effective_message.reply_text(
        tr(
            lang, "mystats",
            bypass=int(row["bypass_count"]),
            shorten=int(row["shorten_count"]),
            cache=int(row["cache_hits"]),
            failed=int(row["failed_count"]),
            since=since,
            rank=rank,
            total=total,
        ),
        parse_mode=ParseMode.HTML,
        link_preview_options=LPM,
    )


async def cmd_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = context.bot_data["db"]
    await context.bot_data["users"].register(update.effective_user)
    lang = await _lang(update, context)

    rows = await db.top_users(10)
    if not rows:
        text = tr(lang, "top_empty")
    else:
        lines = []
        for position, row in enumerate(rows, start=1):
            if row["username"]:
                name = f"@{row['username']}"
            else:
                name = row["first_name"] or "user"
            lines.append(tr(lang, "top_row", pos=position,
                            name=html.escape(name), count=row["total"]))
        text = tr(lang, "top", list="\n".join(lines))

    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, link_preview_options=LPM
    )


async def cmd_quota(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show today's usage, effective limits and the reset countdown."""
    user = update.effective_user
    if user is None:
        return
    await context.bot_data["users"].register(user)
    lang = await _lang(update, context)

    quotas = context.bot_data["quotas"]
    st = await quotas.status(user.id)

    unlimited = tr(lang, "quota_unlimited")
    fmt = lambda v: unlimited if v is None else str(v)
    if st["exempt"] == "admin":
        extra = tr(lang, "quota_admin")
    elif st["exempt"] == "premium":
        extra = tr(lang, "quota_premium")
    else:
        extra = ""

    await update.effective_message.reply_text(
        tr(
            lang, "quota",
            bypass_used=st["bypass_used"], bypass_limit=fmt(st["bypass_limit"]),
            shorten_used=st["shorten_used"], shorten_limit=fmt(st["shorten_limit"]),
            reset=st["reset_text"], extra=extra,
        ),
        parse_mode=ParseMode.HTML,
        link_preview_options=LPM,
    )


async def cmd_lang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await context.bot_data["users"].register(update.effective_user)
    lang = await _lang(update, context)

    buttons = [
        [InlineKeyboardButton(
            f"{name}" + (" ✅" if code == lang else ""),
            callback_data=f"lang:{code}",
        )]
        for code, name in LANGUAGES.items()
    ]
    await update.effective_message.reply_text(
        tr(lang, "lang_prompt"),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(buttons),
    )
