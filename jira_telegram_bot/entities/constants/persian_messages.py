"""Persian messages for daily task tracking."""

# Task status questions
TASK_NOT_STARTED = "چرا این تسک را شروع نکرده‌اید؟"
HOURS_TODAY = "چند ساعت امروز روی این تسک کار کرده‌اید؟"
WORKLOG_MISSING = "این تسک تکمیل شده است. چند ساعت روی آن کار کرده‌اید؟"
STATUS_REGRESSED = "⚠️ تسک شما از Review به Backlog برگشت"

# Task header
TASK_HEADER = """
📋 تسک: {issue_key}
🔗 لینک: {issue_url}
📝 عنوان: {summary}
📊 وضعیت: {status}
"""

TASK_HEADER_WITH_DATES = """
📋 تسک: {issue_key}
🔗 لینک: {issue_url}
📝 عنوان: {summary}
📊 وضعیت: {status}
🎯 شروع هدف: {target_start}
🏁 پایان هدف: {target_end}
"""

# Added only when the issue is actually in a sprint. "اسپرینت: N/A" is
# noise on the line meant to be most useful, and most issues here carry
# no sprint at all.
TASK_SPRINT = "📅 اسپرینت: {sprint_name}\n"

TASK_DESCRIPTION = """
📄 توضیحات: {description}
"""

# Delay reasons (buttons)
DELAY_WAITING_APPROVAL = "منتظر تایید"
DELAY_TECHNICAL_BLOCKER = "مشکل فنی"
DELAY_OTHER_PRIORITIES = "اولویت دیگر"
DELAY_MISSING_REQUIREMENTS = "نیازمندی ناقص"
DELAY_DEPENDENCY_NOT_READY = "وابستگی آماده نیست"
DELAY_OTHER = "سایر"

# Hours buttons
HOURS_1 = "۱ ساعت"
HOURS_2 = "۲ ساعت"
HOURS_3 = "۳ ساعت"
HOURS_4 = "۴ ساعت"
HOURS_6 = "۶ ساعت"
HOURS_8 = "۸ ساعت"
HOURS_CUSTOM = "سایر"

# Actions
REQUEST_SUBTASKS = "درخواست زیرتسک"
# ── Daily digest ───────────────────────────────────────────
DIGEST_GREETING = "☀️ صبح بخیر!"

DIGEST_UNBLOCKED_HEADER = "🔓 بلاکر این تسک‌ها تمام شده — می‌توانید شروع کنید:"
DIGEST_REGRESSED_HEADER = "⚠️ این تسک‌ها به عقب برگشته‌اند:"
DIGEST_IN_FLIGHT_HEADER = "🔄 در جریان:"
DIGEST_WAITING_HEADER = "📌 منتظر شروع:"
DIGEST_BACKLOG_NOTE = "({count} مورد در بک‌لاگ است و امروز پرسیده نمی‌شود.)"

DIGEST_ASK = """
امروز چه کار کردید؟ همینجا بنویسید — مثلاً:
«۳ ساعت روی فیلترهای تاریخچه کار کردم و ۲ ساعت ریموت روی ویجت»

اگر ترجیح می‌دهید تسک‌به‌تسک بپرسم، /tasks را بزنید.
"""

DIGEST_NOTHING = """
☀️ صبح بخیر!
امروز تسکی که نیاز به بررسی داشته باشد ندارید.
"""

DIGEST_AFTER_REPORT = "ثبت شد. ✅"

DIGEST_REMAINING = """
برای {count} تسک باقی‌مانده هنوز چیزی ثبت نشده. یکی‌یکی می‌پرسم.
"""

DIGEST_ALL_COVERED = """
همه تسک‌های امروز ثبت شد. ممنون! 🙏
"""

SKIP_TASK = "رد کردن"
FINISH_LATER = "بقیه را بعداً"
CHECK_PAUSED = """
باشه، بقیه تسک‌ها را بعداً می‌پرسم.
هر وقت خواستید /daily را بزنید تا ادامه دهیم.
"""

# Confirmations
WORKLOG_RECORDED = "✅ ثبت شد: {} ساعت"
DELAY_RECORDED = "✅ دلیل تاخیر ثبت شد"
HOURS_RECORDED = "✅ زمان ثبت شد: {} ساعت"
SUBTASK_REQUEST_SENT = "✅ درخواست زیرتسک به مدیر محصول ارسال شد"
TASK_SKIPPED = "رد شد"

# Custom input prompts
ENTER_CUSTOM_HOURS = "لطفاً تعداد ساعات را وارد کنید (عدد):"
ENTER_CUSTOM_DELAY_REASON = "لطفاً دلیل تاخیر را بنویسید:"

# Status regression notification
STATUS_REGRESSION_MESSAGE = """
⚠️ تسک شما به Backlog برگشت

📋 تسک: {issue_key}
📝 عنوان: {summary}
📊 از {from_status} به {to_status}
👤 توسط: {changed_by}
🕐 زمان: {changed_at}
{reason_text}
"""

REASON_TEXT = "📝 دلیل: {reason}"

# PO notification
PO_SUBTASK_REQUEST = """
📋 درخواست ایجاد زیرتسک

👤 از طرف: {assignee}
📋 برای تسک: {issue_key}
📝 عنوان: {summary}

لطفاً زیرتسک‌های لازم را ایجاد کنید.
"""

# Daily summary
DAILY_SUMMARY_HEADER = "📊 گزارش روزانه تسک‌ها"
NO_TASKS_TODAY = "✅ همه تسک‌ها وضعیت مناسبی دارند!"
TASKS_NEEDING_ATTENTION = "⚠️ تسک‌های نیازمند توجه:"

# Error messages
ERROR_RECORDING_WORKLOG = "❌ خطا در ثبت worklog"
ERROR_INVALID_HOURS = "❌ عدد وارد شده معتبر نیست"
ERROR_FETCHING_TASKS = "❌ خطا در دریافت تسک‌ها"

# Welcome message
DAILY_CHECK_START = """
سلام! 👋
زمان بررسی روزانه تسک‌های شماست.
لطفاً به سوالات زیر پاسخ دهید:
"""

DAILY_CHECK_COMPLETE = """
✅ بررسی روزانه تکمیل شد!
از همکاری شما متشکریم.
"""

# Generic messages
DAILY_TASK_CHECK_TITLE = "بررسی روزانه تسک‌ها"
THANK_YOU = "متشکریم!"
ERROR_MESSAGE = "❌ خطا رخ داد"

# ── free-text worklog reporting ──────────────────────
WORKLOG_PARSING = "⏳ در حال بررسی گزارش شما..."
WORKLOG_NO_TASKS = "❌ تسک بازی برای شما پیدا نشد."
WORKLOG_NOT_UNDERSTOOD = (
    "متوجه نشدم چقدر و روی چه کاری وقت گذاشتید.\n"
    "مثال: «امروز ۳ ساعت روی رفع باگ ورود کار کردم»"
)
WORKLOG_CONFIRM_HEADER = "📝 این موارد را ثبت کنم؟"
WORKLOG_CONFIRM_LINE = "• {hours} ساعت — {issue_key}: {summary}"
WORKLOG_CONFIRM_BUTTON = "✅ ثبت کن"
WORKLOG_CANCEL_BUTTON = "❌ لغو"
WORKLOG_CANCELLED = "لغو شد. چیزی ثبت نشد."
WORKLOG_SAVING = "⏳ در حال ثبت در جیرا..."
WORKLOG_ALREADY_SAVED = "این گزارش قبلاً ثبت شده است."
WORKLOG_SAVED_HEADER = "✅ ثبت شد:"
WORKLOG_SAVED_LINE = "• {hours} ساعت روی {issue_key}"
WORKLOG_SAVE_FAILED_LINE = "• ❌ {issue_key} ثبت نشد"
WORKLOG_OTHER_TASK_BUTTON = "🔍 تسک دیگر"
WORKLOG_SKIP_SPLIT_BUTTON = "⏭ رد کن"
WORKLOG_SPLIT_SKIPPED = "این مورد ثبت نشد."
QUESTION_THINKING = "🤔 در حال بررسی تسک‌های شما..."
QUESTION_NO_ANSWER = "نتوانستم پاسخی پیدا کنم."
FREE_TEXT_HELP = (
    "سلام! 👋\n"
    "می‌توانید زمان کارتان را بگویید — مثلاً «امروز ۳ ساعت روی رفع باگ ورود کار کردم» —\n"
    "یا درباره تسک‌هایتان بپرسید، مثلاً «این هفته چه تسک‌هایی دارم؟»"
)
WORKLOG_NEEDS_DETAIL = (
    "باشه! بگویید چند ساعت و روی چه کاری.\n"
    "مثلاً: «۳ ساعت روی رفع باگ ورود» یا «۲ ساعت پارسچت، ۱ ساعت مستندات»"
)
# ── voice messages ───────────────────────────────────
VOICE_TRANSCRIBING = "🎧 در حال گوش دادن..."
VOICE_HEARD = "🎧 شنیدم:\n«{text}»"
VOICE_FAILED = (
    "صدا را نتوانستم تبدیل کنم. لطفاً دوباره بفرستید یا همان را بنویسید."
)
VOICE_UNAVAILABLE = (
    "الان نمی‌توانم پیام صوتی را پردازش کنم. لطفاً متن بفرستید."
)

WORKLOG_YOUR_TASKS = "تسک‌های باز شما:"
WORKLOG_MORE_TASKS = "و {count} تسک دیگر."
WORKLOG_KEY_INVALID = (
    "کلید تسک را به این شکل بنویسید: PARSCHAT-123\n"
    "یا اگر تسکی برایش ثبت نشده، «⏭ رد کن» را بزنید."
)
WORKLOG_KEY_NOT_YOURS = (
    "«{issue_key}» بین تسک‌های باز شما نیست. "
    "اگر مطمئنید، اول آن را در جیرا به خودتان اختصاص دهید."
)

# ── end-of-day summary of what Jira already holds ───
EVENING_SUMMARY_HEADER = "🌆 <b>خلاصه ساعت‌های ثبت‌شده امروز</b> ({date})\n\n"
EVENING_SUMMARY_NOTHING = "تا الان هیچ ساعتی برای امروز در Jira ثبت نشده است.\n"
EVENING_SUMMARY_LINE = "• {issue}{title}: {hours} ساعت ({source})\n"
EVENING_SOURCE_GIT = "git"
EVENING_SOURCE_MANUAL = "دستی"
EVENING_SOURCE_BOTH = "git و دستی"
EVENING_SUMMARY_TOTALS = (
    "\nمجموع: <b>{total}</b> ساعت از {target} ساعت\n"
    "🤖 ثبت‌شده از روی commitها: {git} ساعت\n"
    "✍️ ثبت دستی: {manual} ساعت\n"
)
EVENING_SUMMARY_MISSING = "\n⏳ حدود <b>{missing}</b> ساعت از روز کاری ثبت نشده است.\n"
EVENING_SUMMARY_COMPLETE = "\n✅ ساعت‌های امروز کامل است.\n"
EVENING_SUMMARY_INVITE = (
    "\nبرای ثبت بقیه کارها همین‌جا بنویسید یا ویس بفرستید، "
    "مثلاً «۲ ساعت جلسه روی PARSCHAT-123». "
    "ساعت‌های git تخمینی‌اند، پس فقط کارهایی را بگویید که ثبت نشده‌اند."
)
