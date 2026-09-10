"""Internationalisation: UI strings for every supported language.

Add a new language by adding a dict under STRINGS with the same keys —
any missing key automatically falls back to English. A smoke test asserts
that the English and Hindi key sets stay in sync.
"""

LANGUAGES = {"en": "English", "hi": "हिन्दी"}
DEFAULT_LANG = "en"

STRINGS = {
    # ------------------------------------------------------------------ en --
    "en": {
        "start": (
            "👋 <b>Hi {name}!</b>\n\n"
            "I'm a <b>link bypass &amp; shortener</b> bot.\n\n"
            "<b>What I can do</b>\n"
            "1️⃣ Send an ad-shortened link (droplink, gplinks, linkvertise, "
            "adfly, ouo, rocklinks, mediafire, gofile…) → I extract the "
            "<b>direct link</b> — no ads, no waiting.\n"
            "2️⃣ Send any long URL → I <b>shorten</b> it (is.gd).\n\n"
            "<b>Commands</b>\n"
            "• <code>/bypass &lt;link&gt;</code> — force a bypass\n"
            "• <code>/shorten &lt;url&gt; [alias]</code> — force a shorten\n"
            "• <code>/mystats</code> — your usage stats\n"
            "• <code>/top</code> — most active users\n"
            "• <code>/quota</code> — your daily quota &amp; usage\n"
            "• <code>/lang</code> — change language\n"
            "• <code>/help</code> — full guide\n\n"
            "💡 <b>In groups:</b> use the commands.\n"
            "<b>In private chat:</b> just paste the link. 🚀"
        ),
        "help": (
            "ℹ️ <b>How this bot works</b>\n\n"
            "<b>1. Bypass ad-shortened links</b>\n"
            "Send a link from a supported shortener and I'll resolve it to "
            "the final, direct URL. Automatic in private chat; in groups use "
            "<code>/bypass &lt;link&gt;</code> (or reply to a link with "
            "<code>/bypass</code>).\n\n"
            "<b>2. Shorten long links</b>\n"
            "Any plain URL longer than {min_len} characters gets shortened "
            "via is.gd. Use <code>/shorten &lt;url&gt; myalias</code> for a "
            "custom alias (5-30 chars, letters/digits/-/_).\n\n"
            "⚡ <b>Caching</b> — results are cached for {ttl}h, so popular "
            "links resolve instantly.\n"
            "🛡 <b>Fair use</b> — please wait {cooldown}s between links.\n"
            "🪙 <b>Daily quota</b> — {dq} bypasses and {sq} shortens per "
            "day; cached results are free. <code>/quota</code> shows where "
            "you stand.\n"
            "🌐 <b>Language</b> — <code>/lang</code> to switch ({langs} "
            "supported).\n\n"
            "<b>Supported shorteners &amp; hosts</b>\n"
            "{supported}\n\n"
            "<i>Note: bypassing depends on third-party sites — if one breaks, "
            "the bot tells you instead of hanging.</i>{admin}"
        ),
        "help_admin": (
            "\n\n<b>Admin commands</b>\n"
            "• <code>/stats</code> — global statistics\n"
            "• <code>/health</code> — run a health check now\n"
            "• <code>/update</code> — check library updates "
            "(<code>/update apply</code> to install)\n"
            "• <code>/broadcast &lt;text&gt;</code> (or reply) — DM all users\n"
            "• <code>/purgecache</code> — clear the link cache\n"
            "• <code>/setquota &lt;user&gt; &lt;b&gt; &lt;s&gt;</code> — per-user daily "
            "limits\n"
            "• <code>/setpremium &lt;user&gt; on|off</code> — quota-exempt users"
        ),
        "bypassing": (
            "🔎 <b>Bypassing</b> <code>{host}</code> …\n"
            "<i>This can take up to {secs}s — tap Cancel if you're in a "
            "hurry.</i>"
        ),
        "bypass_ok": (
            "✅ <b>Bypassed</b>{cache}\n\n<code>{link}</code>\n\n"
            "🔗 <b>Shortener:</b> <code>{host}</code>"
        ),
        "cache_tag": " <i>(from cache)</i>",
        "bypass_fail": (
            "❌ <b>Bypass failed</b> — <code>{host}</code>\n\n{reason}"
        ),
        "reason_unsupported": "No bypasser exists for this shortener yet — see /help.",
        "reason_unreachable": "The site is unreachable, behind Cloudflare, or returned an error page.",
        "reason_failed": "The bypass script couldn't crack this link (patched, expired or invalid link).",
        "reason_timeout": "The bypass took too long and was aborted.",
        "reason_credentials": "This host needs private credentials (gdtot / appdrive / sharer.pw) that this bot doesn't store.",
        "reason_unavailable": "The bypass engine is not installed on the server.",
        "reason_unsafe": "That URL contains characters the engine refuses to process (quotes / backslash).",
        "reason_cloudflare": "Cloudflare is protecting this site with an interactive human verification — it can't be solved from a server. Try opening the link in your browser and re-sending it after it clears.",
        "reason_cf_cooldown": "This site kept serving Cloudflare verifications, so it is temporarily blocked to prevent a verification loop. Try again in a few minutes.",
        "cancelled": "🚫 <b>Bypass cancelled.</b>",
        "cancel_answer_done": "Cancelled.",
        "cancel_answer_not_yours": "This button isn't yours 😉",
        "cancel_answer_late": "Too late — this bypass already finished.",
        "btn_cancel": "❌ Cancel",
        "btn_copy": "📋 Copy link",
        "shorten_ok": (
            "✂️ <b>Shortened</b>{cache}\n\n<code>{link}</code>\n\n"
            "🌍 <b>Original:</b> <code>{host}</code> ({chars} chars)"
        ),
        "shorten_fail": (
            "❌ <b>Shortening failed</b> — <code>{host}</code>\n\n{reason}"
        ),
        "slow_down": "⏳ <b>Easy!</b> Please wait {wait}s between links.",
        "usage_bypass": (
            "Usage: <code>/bypass &lt;link&gt;</code>\n"
            "or reply to a message that contains a link with <code>/bypass</code>."
        ),
        "usage_shorten": (
            "Usage: <code>/shorten &lt;url&gt; [alias]</code>\n"
            "Example: <code>/shorten https://example.com/very/long/page mypage</code>"
        ),
        "usage_broadcast": (
            "Usage: <code>/broadcast &lt;text&gt;</code>\n"
            "or reply to any message with <code>/broadcast</code> to send it "
            "to everyone."
        ),
        "not_shortener": (
            "⚠️ <code>{host}</code> isn't in the known shortener list — "
            "I'll try anyway…"
        ),
        "admin_only": "🔒 Admins only.",
        "error_generic": "😵 Something went wrong on my side. Please try again.",
        "stats": (
            "📊 <b>Bot statistics</b>\n\n"
            "👥 <b>Users:</b> {users} ({blocked} blocked)\n"
            "🔗 <b>Bypassed links:</b> {bypass}\n"
            "✂️ <b>Shortened links:</b> {shorten}\n"
            "⚡ <b>Cache hits:</b> {cache_hit} / misses: {cache_miss}\n"
            "🚫 <b>Cancelled:</b> {cancelled}\n"
            "🪙 <b>Quota blocks:</b> {denied}\n"
            "📦 <b>Cache entries:</b> {entries}\n"
            "🩺 <b>Health:</b> {health}\n"
            "⏱ <b>Uptime:</b> {uptime}"
        ),
        "mystats": (
            "👤 <b>Your stats</b>\n\n"
            "🔗 <b>Bypassed:</b> {bypass}\n"
            "✂️ <b>Shortened:</b> {shorten}\n"
            "⚡ <b>Served from cache:</b> {cache}\n"
            "❌ <b>Failed attempts:</b> {failed}\n"
            "📅 <b>Member since:</b> {since}\n"
            "🏆 <b>Rank:</b> #{rank} of {total} users"
        ),
        "top": "🏆 <b>Top users</b>\n\n{list}",
        "top_row": "{pos}. {name} — {count} links",
        "top_empty": "Nobody has bypassed anything yet. Be the first! 🚀",
        "lang_prompt": (
            "🌐 <b>Choose your language</b>\n"
            "All bot messages will use it from now on."
        ),
        "lang_set": "✅ Language set to <b>{lang}</b>. Try /help to see it in action.",
        "broadcast_started": "📣 Broadcasting to {count} users…",
        "broadcast_done": (
            "📣 <b>Broadcast complete</b>\n"
            "✅ Delivered: {sent}\n"
            "🚫 Blocked (removed): {blocked}\n"
            "⚠️ Failed: {failed}"
        ),
        "purge_done": "🧹 Cache cleared — {count} entries removed.",
        "health_header": "🩺 <b>Health check</b> — {when}\n\n{rows}\n{overall}",
        "health_row": "{icon} <b>{name}</b> — {detail}\n",
        "check_db": "Database",
        "check_net": "Internet",
        "check_isgd": "is.gd shortener",
        "check_tiny": "tinyurl shortener",
        "check_engine": "Bypass engine",
        "health_ok": "Overall: ✅ all systems operational",
        "health_degraded": "Overall: ⚠️ degraded — some checks failed",
        "health_down": "Overall: ❌ problems detected — core features affected",
        "health_running": "🩺 Running health checks…",
        "update_header": "⬆️ <b>Dependency check</b>\n\n{rows}",
        "update_ok": "✅ All dependencies are up to date.",
        "update_row": "• <code>{pkg}</code>: {installed} → <b>{latest}</b>\n",
        "update_applied": (
            "📦 <b>Dependencies updated:</b>\n{pkgs}\n\n"
            "The bot will restart now — systemd / Docker brings it back "
            "automatically. If you run it locally, start it again with "
            "<code>python bot.py</code>."
        ),
        "update_failed": "⚠️ <b>Update failed</b>:\n<code>{err}</code>",
        "update_hint": (
            "\n\nApply now: <code>/update apply</code> "
            "(or enable <code>AUTO_UPDATE=true</code>)"
        ),
        "notify_health": "🩺 <b>Bot health changed: {status}</b>\n\n{detail}",
        "notify_update": (
            "⬆️ <b>Updates available</b>\n{pkgs}\n\n"
            "Auto-update is disabled. Apply with /update apply or update.sh."
        ),
        "restart_note": "♻️ Restarting to apply updates…",
        # ------------------------------------------------- v3: quotas --
        "quota": (
            "🪙 <b>Your daily quota</b>\n\n"
            "🔗 <b>Bypasses today:</b> {bypass_used} / {bypass_limit}\n"
            "✂️ <b>Shortens today:</b> {shorten_used} / {shorten_limit}\n"
            "⏰ <b>Resets in:</b> {reset}\n\n"
            "⚡ <i>Cached results are free — they never count.</i>{extra}"
        ),
        "quota_unlimited": "∞",
        "quota_premium": "\n⭐ <b>Premium</b> — daily quotas don't apply to you.",
        "quota_admin": "\n🛡 <b>Admin</b> — daily quotas don't apply to you.",
        "quota_exceeded": (
            "🚫 <b>Daily {kind} limit reached</b>\n\n"
            "You've used {used} of {limit} today — your quota resets in "
            "{reset}.\n\n"
            "💡 Cached links still work for free, and <code>/quota</code> "
            "shows your usage anytime."
        ),
        "quota_kind_bypass": "bypass",
        "quota_kind_shorten": "shorten",
        "usage_setquota": (
            "Usage: <code>/setquota &lt;user_id&gt; &lt;bypass&gt; &lt;shorten&gt;</code>\n"
            "Both numbers are per-day limits (0 = unlimited).\n"
            "Or <code>/setquota &lt;user_id&gt; default</code> to fall back "
            "to the global limits.\n"
            "Example: <code>/setquota 123456789 50 100</code>"
        ),
        "setquota_done": (
            "✅ Quota for <code>{user}</code> updated:\n"
            "🔗 Bypass: {bypass}/day · ✂️ Shorten: {shorten}/day"
        ),
        "setquota_reset_done": (
            "✅ Custom quota for <code>{user}</code> cleared — global "
            "limits apply again."
        ),
        "usage_setpremium": (
            "Usage: <code>/setpremium &lt;user_id&gt; [on|off]</code>\n"
            "Premium users are exempt from daily quotas."
        ),
        "setpremium_on": "⭐ <code>{user}</code> is now <b>premium</b> (quota-exempt).",
        "setpremium_off": "➖ <code>{user}</code> is no longer premium.",
        "user_not_found": (
            "🤷 User <code>{user}</code> isn't registered yet — they need to "
            "/start the bot first."
        ),
    },
    # ------------------------------------------------------------------ hi --
    "hi": {
        "start": (
            "👋 <b>नमस्ते {name}!</b>\n\n"
            "मैं एक <b>लिंक बायपास और शॉर्टनर</b> बॉट हूँ।\n\n"
            "<b>मैं क्या करता हूँ</b>\n"
            "1️⃣ ऐड-वाला शॉर्ट लिंक भेजें (droplink, gplinks, linkvertise, "
            "adfly, ouo, rocklinks, mediafire, gofile…) → मैं <b>डायरेक्ट "
            "लिंक</b> निकाल दूँगा — बिना विज्ञापन, बिना इंतज़ार।\n"
            "2️⃣ कोई लंबा URL भेजें → मैं उसे <b>छोटा</b> कर दूँगा (is.gd)।\n\n"
            "<b>कमांड्स</b>\n"
            "• <code>/bypass &lt;link&gt;</code> — बायपास करें\n"
            "• <code>/shorten &lt;url&gt; [alias]</code> — छोटा करें\n"
            "• <code>/mystats</code> — आपके आँकड़े\n"
            "• <code>/top</code> — सबसे एक्टिव यूज़र्स\n"
            "• <code>/quota</code> — आपकी डेली कोटा और इस्तेमाल\n"
            "• <code>/lang</code> — भाषा बदलें\n"
            "• <code>/help</code> — पूरी जानकारी\n\n"
            "💡 <b>ग्रुप में:</b> कमांड्स इस्तेमाल करें।\n"
            "<b>प्राइवेट चैट में:</b> बस लिंक पेस्ट करें। 🚀"
        ),
        "help": (
            "ℹ️ <b>यह बॉट कैसे काम करता है</b>\n\n"
            "<b>1. ऐड-वाले लिंक बायपास करें</b>\n"
            "सपोर्टेड शॉर्टनर का लिंक भेजें, मैं उसे फाइनल डायरेक्ट URL में "
            "बदल दूँगा। प्राइवेट चैट में अपने-आप; ग्रुप में <code>/bypass "
            "&lt;link&gt;</code> (या किसी लिंक पर रिप्लाई करके <code>/bypass</"
            "code>)।\n\n"
            "<b>2. लंबे लिंक छोटे करें</b>\n"
            "{min_len} कैरेक्टर से लंबा कोई भी URL is.gd से छोटा हो जाता है। "
            "कस्टम एलियास के लिए: <code>/shorten &lt;url&gt; myalias</code> "
            "(5-30 कैरेक्टर, अक्षर/अंक/-/_)।\n\n"
            "⚡ <b>कैशिंग</b> — रिज़ल्ट {ttl} घंटे तक कैश रहते हैं, पॉपुलर लिंक "
            "इंस्टेंट मिलते हैं।\n"
            "🛡 <b>फेयर यूज़</b> — दो लिंक के बीच {cooldown} सेकंड रुकें।\n"
            "🪙 <b>डेली कोटा</b> — रोज़ {dq} बायपास और {sq} शॉर्टन; कैश "
            "रिज़ल्ट मुफ़्त हैं। <code>/quota</code> से अपनी जानकारी देखें।\n"
            "🌐 <b>भाषा</b> — <code>/lang</code> से बदलें ({langs} उपलब्ध)।"
            "\n\n<b>सपोर्टेड शॉर्टनर और होस्ट</b>\n{supported}\n\n"
            "<i>नोट: बायपास थर्ड-पार्टी साइटों पर निर्भर है — कोई साइट ब्रेक हो "
            "तो बॉट बता देगा, अटकेगा नहीं।</i>{admin}"
        ),
        "help_admin": (
            "\n\n<b>एडमिन कमांड्स</b>\n"
            "• <code>/stats</code> — कुल आँकड़े\n"
            "• <code>/health</code> — अभी हेल्थ चेक चलाएँ\n"
            "• <code>/update</code> — अपडेट चेक (<code>/update apply</code> "
            "से इंस्टॉल)\n"
            "• <code>/broadcast &lt;text&gt;</code> (या रिप्लाई) — सबको DM करें\n"
            "• <code>/purgecache</code> — कैश साफ़ करें\n"
            "• <code>/setquota &lt;user&gt; &lt;b&gt; &lt;s&gt;</code> — प्रति-यूज़र "
            "डेली लिमिट\n"
            "• <code>/setpremium &lt;user&gt; on|off</code> — कोटा-मुक्त यूज़र्स"
        ),
        "bypassing": (
            "🔎 <b>बायपास हो रहा है</b> <code>{host}</code> …\n"
            "<i>इसमें {secs} सेकंड तक लग सकते हैं — जल्दी है तो Cancel दबाएँ।</i>"
        ),
        "bypass_ok": (
            "✅ <b>बायपास हो गया</b>{cache}\n\n<code>{link}</code>\n\n"
            "🔗 <b>शॉर्टनर:</b> <code>{host}</code>"
        ),
        "cache_tag": " <i>(कैश से)</i>",
        "bypass_fail": "❌ <b>बायपास फेल</b> — <code>{host}</code>\n\n{reason}",
        "reason_unsupported": "इस शॉर्टनर का बायपासर अभी नहीं है — /help देखें।",
        "reason_unreachable": "साइट बंद है, Cloudflare पीछे है, या एरर पेज दे रही है।",
        "reason_failed": "इस लिंक को क्रैक नहीं कर पाए (साइट ने पैच कर दिया / लिंक एक्सपायर्ड / गलत लिंक)।",
        "reason_timeout": "बायपास में बहुत समय लग गया, रद्द कर दिया।",
        "reason_credentials": "इस होस्ट के लिए प्राइवेट क्रेडेंशियल चाहिए (gdtot / appdrive / sharer.pw) जो यह बॉट स्टोर नहीं करता।",
        "reason_unavailable": "सर्वर पर बायपास इंजन इंस्टॉल नहीं है।",
        "reason_unsafe": "इस URL में कुछ कैरेक्टर हैं जिन्हें इंजन प्रोसेस नहीं करता (कोट्स / बैकस्लैश)।",
        "reason_cloudflare": "इस साइट को Cloudflare की इंटरैक्टिव वेरिफिकेशन से बचाया गया है — इसे सर्वर से सॉल्व नहीं किया जा सकता। लिंक को ब्राउज़र में खोलकर, वेरिफिकेशन पास होने के बाद दोबारा भेजें।",
        "reason_cf_cooldown": "इस साइट ने बार-बार Cloudflare वेरिफिकेशन दिखाया, इसलिए वेरिफिकेशन लूप से बचने के लिए इसे थोड़ी देर के लिए ब्लॉक कर दिया गया है। कुछ मिनट बाद कोशिश करें।",
        "cancelled": "🚫 <b>बायपास रद्द कर दिया गया।</b>",
        "cancel_answer_done": "रद्द कर दिया।",
        "cancel_answer_not_yours": "यह बटन आपका नहीं है 😉",
        "cancel_answer_late": "देर हो गई — यह बायपास पहले ही पूरा हो चुका है।",
        "btn_cancel": "❌ रद्द करें",
        "btn_copy": "📋 लिंक कॉपी करें",
        "shorten_ok": (
            "✂️ <b>छोटा कर दिया</b>{cache}\n\n<code>{link}</code>\n\n"
            "🌍 <b>ओरिजिनल:</b> <code>{host}</code> ({chars} कैरेक्टर)"
        ),
        "shorten_fail": "❌ <b>शॉर्टन फेल</b> — <code>{host}</code>\n\n{reason}",
        "slow_down": "⏳ <b>रुकिए!</b> दो लिंक के बीच {wait} सेकंड रुकें।",
        "usage_bypass": (
            "इस्तेमाल: <code>/bypass &lt;link&gt;</code>\n"
            "या किसी लिंक वाले मैसेज पर रिप्लाई करके <code>/bypass</code>।"
        ),
        "usage_shorten": (
            "इस्तेमाल: <code>/shorten &lt;url&gt; [alias]</code>\n"
            "उदाहरण: <code>/shorten https://example.com/very/long/page mypage</code>"
        ),
        "usage_broadcast": (
            "इस्तेमाल: <code>/broadcast &lt;text&gt;</code>\n"
            "या किसी मैसेज पर रिप्लाई करके <code>/broadcast</code>।"
        ),
        "not_shortener": (
            "⚠️ <code>{host}</code> ज्ञात शॉर्टनर लिस्ट में नहीं है — फिर भी "
            "कोशिश करता हूँ…"
        ),
        "admin_only": "🔒 सिर्फ़ एडमिन के लिए।",
        "error_generic": "😵 मेरी तरफ़ से कुछ गड़बड़ हो गई। दोबारा कोशिश करें।",
        "stats": (
            "📊 <b>बॉट आँकड़े</b>\n\n"
            "👥 <b>यूज़र्स:</b> {users} ({blocked} ब्लॉक्ड)\n"
            "🔗 <b>बायपास:</b> {bypass}\n"
            "✂️ <b>शॉर्टन:</b> {shorten}\n"
            "⚡ <b>कैश हिट:</b> {cache_hit} / मिस: {cache_miss}\n"
            "🚫 <b>रद्द:</b> {cancelled}\n"
            "🪙 <b>कोटा ब्लॉक:</b> {denied}\n"
            "📦 <b>कैश एंट्री:</b> {entries}\n"
            "🩺 <b>हेल्थ:</b> {health}\n"
            "⏱ <b>अपटाइम:</b> {uptime}"
        ),
        "mystats": (
            "👤 <b>आपके आँकड़े</b>\n\n"
            "🔗 <b>बायपास:</b> {bypass}\n"
            "✂️ <b>शॉर्टन:</b> {shorten}\n"
            "⚡ <b>कैश से मिले:</b> {cache}\n"
            "❌ <b>फेल:</b> {failed}\n"
            "📅 <b>मेंबर से:</b> {since}\n"
            "🏆 <b>रैंक:</b> #{rank} / {total} यूज़र्स"
        ),
        "top": "🏆 <b>टॉप यूज़र्स</b>\n\n{list}",
        "top_row": "{pos}. {name} — {count} लिंक",
        "top_empty": "अभी किसी ने कुछ बायपास नहीं किया। पहले आप करें! 🚀",
        "lang_prompt": (
            "🌐 <b>अपनी भाषा चुनें</b>\n"
            "अब से सारे मैसेज इसी भाषा में आएँगे।"
        ),
        "lang_set": "✅ भाषा बदल दी गई: <b>{lang}</b>। /help देखें।",
        "broadcast_started": "📣 {count} यूज़र्स को भेजा जा रहा है…",
        "broadcast_done": (
            "📣 <b>ब्रॉडकास्ट पूरा</b>\n"
            "✅ डिलीवर: {sent}\n"
            "🚫 ब्लॉक्ड (हटाए): {blocked}\n"
            "⚠️ फेल: {failed}"
        ),
        "purge_done": "🧹 कैश साफ़ — {count} एंट्री हटाई गईं।",
        "health_header": "🩺 <b>हेल्थ चेक</b> — {when}\n\n{rows}\n{overall}",
        "health_row": "{icon} <b>{name}</b> — {detail}\n",
        "check_db": "डेटाबेस",
        "check_net": "इंटरनेट",
        "check_isgd": "is.gd शॉर्टनर",
        "check_tiny": "tinyurl शॉर्टनर",
        "check_engine": "बायपास इंजन",
        "health_ok": "नतीजा: ✅ सब कुछ ठीक है",
        "health_degraded": "नतीजा: ⚠️ कुछ चेक फेल हैं",
        "health_down": "नतीजा: ❌ समस्या है — मुख्य फीचर प्रभावित",
        "health_running": "🩺 हेल्थ चेक चल रहा है…",
        "update_header": "⬆️ <b>डिपेंडेंसी चेक</b>\n\n{rows}",
        "update_ok": "✅ सब डिपेंडेंसी अप-टू-डेट हैं।",
        "update_row": "• <code>{pkg}</code>: {installed} → <b>{latest}</b>\n",
        "update_applied": (
            "📦 <b>अपडेट हो गए:</b>\n{pkgs}\n\n"
            "बॉट अभी रीस्टार्ट होगा — systemd / Docker अपने-आप वापस ले आएगा। "
            "लोकल चला रहे हैं तो दोबारा <code>python bot.py</code> चलाएँ।"
        ),
        "update_failed": "⚠️ <b>अपडेट फेल:</b>\n<code>{err}</code>",
        "update_hint": (
            "\n\nअभी लगाएँ: <code>/update apply</code> "
            "(या <code>AUTO_UPDATE=true</code> करें)"
        ),
        "notify_health": "🩺 <b>बॉट हेल्थ बदली: {status}</b>\n\n{detail}",
        "notify_update": (
            "⬆️ <b>अपडेट उपलब्ध</b>\n{pkgs}\n\n"
            "ऑटो-अपडेट बंद है। /update apply या update.sh चलाएँ।"
        ),
        "restart_note": "♻️ अपडेट लगाने के लिए रीस्टार्ट हो रहा हूँ…",
        # ------------------------------------------------- v3: quotas --
        "quota": (
            "🪙 <b>आपकी डेली कोटा</b>\n\n"
            "🔗 <b>आज के बायपास:</b> {bypass_used} / {bypass_limit}\n"
            "✂️ <b>आज के शॉर्टन:</b> {shorten_used} / {shorten_limit}\n"
            "⏰ <b>रीसेट होगी:</b> {reset} में\n\n"
            "⚡ <i>कैश रिज़ल्ट मुफ़्त हैं — वो गिनती में नहीं आते।</i>{extra}"
        ),
        "quota_unlimited": "∞",
        "quota_premium": "\n⭐ <b>प्रीमियम</b> — आप पर डेली कोटा लागू नहीं है।",
        "quota_admin": "\n🛡 <b>एडमिन</b> — आप पर डेली कोटा लागू नहीं है।",
        "quota_exceeded": (
            "🚫 <b>आज की {kind} लिमिट पूरी हो गई</b>\n\n"
            "आज आपने {limit} में से {used} इस्तेमाल कर लिए — कोटा {reset} "
            "में रीसेट होगी।\n\n"
            "💡 कैश किए लिंक अब भी मुफ़्त काम करते हैं, और "
            "<code>/quota</code> से इस्तेमाल देख सकते हैं।"
        ),
        "quota_kind_bypass": "बायपास",
        "quota_kind_shorten": "शॉर्टन",
        "usage_setquota": (
            "इस्तेमाल: <code>/setquota &lt;user_id&gt; &lt;bypass&gt; &lt;shorten&gt;</code>\n"
            "दोनों नंबर प्रतिदिन की लिमिट हैं (0 = अनलिमिटेड)।\n"
            "ग्लोबल लिमिट पर वापस जाने के लिए: <code>/setquota &lt;user_id&gt; "
            "default</code>।\n"
            "उदाहरण: <code>/setquota 123456789 50 100</code>"
        ),
        "setquota_done": (
            "✅ <code>{user}</code> की कोटा अपडेट हुई:\n"
            "🔗 बायपास: {bypass}/दिन · ✂️ शॉर्टन: {shorten}/दिन"
        ),
        "setquota_reset_done": (
            "✅ <code>{user}</code> की कस्टम कोटा हटा दी गई — अब ग्लोबल "
            "लिमिट लागू हैं।"
        ),
        "usage_setpremium": (
            "इस्तेमाल: <code>/setpremium &lt;user_id&gt; [on|off]</code>\n"
            "प्रीमियम यूज़र्स डेली कोटा से मुक्त होते हैं।"
        ),
        "setpremium_on": "⭐ <code>{user}</code> अब <b>प्रीमियम</b> है (कोटा-मुक्त)।",
        "setpremium_off": "➖ <code>{user}</code> अब प्रीमियम नहीं है।",
        "user_not_found": (
            "🤷 <code>{user}</code> अभी रजिस्टर्ड नहीं है — पहले उसे बॉट को "
            "/start करना होगा।"
        ),
    },
}


def normalize(lang: str | None) -> str:
    """'en-US' / 'hi_IN' / None -> 'en' / 'hi' / DEFAULT_LANG."""
    if not lang:
        return DEFAULT_LANG
    code = str(lang).split("-")[0].split("_")[0].lower()
    return code if code in STRINGS else DEFAULT_LANG


def tr(lang: str | None, key: str, **fmt) -> str:
    """Translate ``key`` into ``lang`` with English fallback, then .format()."""
    table = STRINGS[normalize(lang)]
    text = table.get(key) or STRINGS[DEFAULT_LANG].get(key) or key
    return text.format(**fmt) if fmt else text


async def resolve_lang(db, lang_cache: dict, tg_user) -> str:
    """User's language: in-memory cache -> DB -> Telegram language_code."""
    user_id = tg_user.id if tg_user else 0
    if user_id in lang_cache:
        return lang_cache[user_id]
    row = await db.get_user(user_id) if db else None
    if row is not None and row["lang"]:
        lang = normalize(row["lang"])
    elif tg_user is not None and getattr(tg_user, "language_code", None):
        lang = normalize(tg_user.language_code)
    else:
        lang = DEFAULT_LANG
    lang_cache[user_id] = lang
    return lang
