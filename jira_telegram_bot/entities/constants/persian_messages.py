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

# Channel tickets: thread messages. Every placeholder is escaped or built as
# HTML by the caller.
TICKET_POST_EDITED = "✏️ متن پیام ویرایش شد و {link} در جیرا به‌روز شد."
TICKET_NO_TEXT = "پیام بدون متن"
TICKET_CREATED = (
    "🎫 <b>تیکت ثبت شد:</b> {link}\n"
    "{summary}\n\n"
    "نوع: {issue_type}\n"
    "مسئول: {assignee}\n"
    "تاییدکننده: {reviewer}\n\n"
    "راهنمای دستورها: /help"
)
TICKET_FILES_SKIPPED = "⚠️ این فایل‌ها به جیرا نرسید، لطفا دستی اضافه شود: {files}"
TICKET_CREATE_FAILED = "⚠️ ثبت این پیام در جیرا بعد از چند تلاش انجام نشد. لطفا دستی ثبت شود."
TICKET_NOT_READY = "این تیکت هنوز در جیرا ثبت نشده است. چند دقیقه بعد دوباره بنویسید."
TICKET_UNASSIGNED = "تعیین نشده"
TICKET_ASSIGNED = "👤 {link} به {assignee} سپرده شد."
TICKET_ASSIGNED_DIRECT = "📋 تیکت {link} به شما سپرده شد:\n{summary}"
TICKET_ASSIGN_USAGE = "برای سپردن تیکت، نام کاربری را بعد از دستور بنویسید: <code>/assign @username</code>"
TICKET_ASSIGN_UNKNOWN = "این کاربر در فهرست اعضا نیست یا نام کاربری جیرا ندارد."
TICKET_ASK_REASON = "{assignee} علت مشکل {link} چه بود؟ بعد از انتخاب علت، تیکت برای تایید فرستاده می‌شود."
TICKET_REASON_SET = "علت ثبت شد: <b>{reason}</b>"
TICKET_REASON_INVALID = "این گزینه دیگر در جیرا وجود ندارد. دوباره /fixed را بفرستید."
TICKET_REASON_NEEDED = "تا وقتی مسئول علت مشکل را انتخاب نکند، تیکت بسته نمی‌شود."
TICKET_IN_REVIEW = (
    "🔍 {link} از نظر مسئول رفع شده است.\n"
    "{reviewer} لطفا بررسی کنید. اگر درست شده «حل شد» یا 👍 بفرستید و اگر هنوز مشکل دارد /reopen را بفرستید."
)
TICKET_RESOLVED = "✅ {link} با تایید تاییدکننده بسته شد. اگر اشتباه است /reopen را بفرستید."
TICKET_RESOLVED_BY_MODEL = (
    "✅ {link} بر اساس پیام تاییدکننده در همین گفتگو بسته شد. اگر اشتباه است /reopen را بفرستید."
)
TICKET_REOPENED = "↩️ {link} دوباره باز شد. {assignee}"
TICKET_NOT_IN_REVIEW = "این تیکت هنوز در مرحله تایید نیست. اول مسئول باید /fixed را بفرستد."
TICKET_ALREADY_REVIEW = "این تیکت منتظر تایید است."
TICKET_ALREADY_CLOSED = "این تیکت بسته شده است."
TICKET_ALREADY_OPEN = "این تیکت باز است."
TICKET_ONLY_ASSIGNEE = "فقط مسئول تیکت می‌تواند این کار را انجام دهد. مسئول: {assignee}"
TICKET_ONLY_REVIEWER = "فقط تاییدکننده تیکت می‌تواند این کار را انجام دهد. تاییدکننده: {reviewer}"
TICKET_ONLY_MEMBERS = "برای این دستور باید با حساب شخصی خودتان پیام بدهید و در فهرست اعضا باشید."
TICKET_NO_ASSIGNEE = "این تیکت مسئول ندارد. اول با /assign مسئول را تعیین کنید."
TICKET_JIRA_FAILED = "⚠️ جیرا این تغییر را نپذیرفت و وضعیت تیکت عوض نشد."
TICKET_JIRA_DOWN = "⚠️ جیرا فعلا جواب نمی‌دهد. چند دقیقه بعد دوباره همین کار را انجام دهید."
TICKET_ASSIGN_LATER = "⏳ جیرا فعلا جواب نمی‌دهد. به محض وصل شدن، تیکت به {assignee} سپرده می‌شود."
TICKET_STATUS = (
    "🎫 {link}\n{summary}\n\n"
    "وضعیت: {status}\n"
    "مسئول: {assignee}\n"
    "تاییدکننده: {reviewer}\n"
    "زمان تخمینی رفع: {estimate}\n"
    "سررسید: {due_date}\n"
    "علت: {reason}"
)
TICKET_STATUS_CHANGED = "📊 وضعیت {link} در جیرا از <b>{old}</b> به <b>{new}</b> تغییر کرد."
TICKET_DUE_CHANGED = "📅 سررسید {link}: {due_date}"
TICKET_COMMENT = "💬 {author} در جیرا نوشت:\n\n{text}"
TICKET_COMMENT_DIRECT = "💬 {author} روی {link} نوشت:\n\n{text}"
TICKET_DUE_REFUSED = "⚠️ جیرا سررسید را نپذیرفت. لطفا دستی ثبت کنید."
TICKET_ESTIMATE_SET = "⏱ زمان تخمینی رفع: {time}\nسررسید تیکت در جیرا هم همین روز می‌شود. آن موقع یادآوری می‌شود. برای تغییر: /eta"
TICKET_ESTIMATE_USAGE = "زمان را بعد از دستور بنویسید، مثلا <code>/eta 2 ساعت دیگه</code> یا <code>/eta فردا ساعت 10</code>"
TICKET_ESTIMATE_DUE = (
    "⏰ {assignee} زمانی که برای رفع {link} گفته بودید رسید.\n"
    "اگر رفع شده /fixed را بفرستید، وگرنه زمان تازه را بنویسید.\n{post}"
)
TICKET_ESTIMATE_DUE_DIRECT = "⏰ زمانی که برای رفع {link} گفته بودید رسید:\n{summary}\n{post}"
TICKET_OPEN_LIST = "🎫 <b>تیکت‌های باز: {count}</b>"
TICKET_OPEN_NONE = "تیکت بازی وجود ندارد."
TICKET_REMINDER = "⏰ <b>{count} تیکت هنوز باز است</b>"
TICKET_REMINDER_THREAD = "⏰ {who}\n{link} {waiting}، {age}\n{post}"
TICKET_REMINDER_DIRECT = "⏰ <b>{count} تیکت منتظر شماست</b>"
TICKET_REMINDER_NEEDS_OWNER = "بدون مسئول، {managers}"
TICKET_REMINDER_NO_ONE = "بدون مسئول"
TICKET_REMINDER_LINE = "• {link} {summary} ({waiting}، {age}) {post}"
TICKET_POST_LINK = "پیام کانال"
TICKET_REMINDER_MORE = "و {count} تیکت دیگر. فهرست کامل: /open"
TICKET_REMINDER_FAILED = "⚠️ {count} پیام در جیرا ثبت نشده است."
TICKET_WAITING_OWNER = "منتظر تعیین مسئول"
TICKET_WAITING_FIX = "منتظر رفع"
TICKET_WAITING_REASON = "منتظر انتخاب علت"
TICKET_WAITING_REVIEW = "منتظر تایید"
TICKET_WAITING_ANSWER = "منتظر پاسخ پشتیبانی به سوال مسئول"
TICKET_AGE_DAYS = "{count} روز"
TICKET_AGE_HOURS = "{count} ساعت"
TICKET_HELP = (
    "<b>دستورها را زیر همان تیکت بنویسید:</b>\n"
    "/status وضعیت تیکت\n"
    "/assign @username سپردن تیکت، بدون نام یعنی خودم\n"
    "/eta فردا ساعت 10 زمان تخمینی رفع، فقط مسئول\n"
    "/fixed مشکل رفع شد، فقط مسئول\n"
    "/resolve تایید و بستن تیکت، فقط تاییدکننده\n"
    "به جای این دو، نوشتن «حل شد» یا فرستادن 👍 و 🙏 هم کافی است\n"
    "/reopen هنوز مشکل دارد\n"
    "/open فهرست تیکت‌های باز این گروه"
)

TICKET_PRIVATE_START = (
    "سلام 👋 از این به بعد خبر تیکت‌های شما همین‌جا می‌آید: وقتی تیکتی به شما سپرده شود، "
    "کسی روی آن نظر بدهد یا زمانی که برای رفع گفته‌اید برسد.\n"
    "تیکت‌هایی که منتظر شماست: /open"
)
TICKET_PRIVATE_HELP = (
    "/open تیکت‌هایی که منتظر شماست\n\n"
    "بقیه دستورها را در گروه و زیر همان تیکت بنویسید، چون آنجا معلوم است منظور کدام تیکت است:\n"
    "/status، /assign، /eta، /fixed، /resolve، /reopen"
)
TICKET_PRIVATE_NONE = "الان تیکتی منتظر شما نیست."
TICKET_PRIVATE_UNKNOWN = "حساب تلگرام شما در فهرست اعضا نیست. به مدیر کانال خبر بدهید."
# The menus Telegram shows when somebody types a slash, in a ticket group and in private.
TICKET_PRIVATE_MENU = (("open", "تیکت‌هایی که منتظر شماست"), ("help", "راهنما"))
TICKET_MENU = (
    ("status", "وضعیت تیکت"),
    ("assign", "سپردن تیکت، بدون نام یعنی خودم"),
    ("eta", "زمان تخمینی رفع، مثلا: فردا ساعت 10"),
    ("fixed", "مشکل رفع شد (مسئول)"),
    ("resolve", "تایید و بستن تیکت (تاییدکننده)"),
    ("reopen", "هنوز مشکل دارد"),
    ("open", "فهرست تیکت‌های باز"),
    ("help", "راهنما"),
)

OKR_REPORT_TITLE = "📊 <b>گزارش هفتگی OKR پشتیبانی</b>\n{start} تا {end}"
OKR_REPORT_OBJECTIVE = "<b>━ {team}</b>\n🎯 {objective}"
OKR_REPORT_RESULT = (
    "{sign} <b>{title}</b>\n"
    "از اول فصل: {period}\n"
    "تیکت‌های هفته گذشته: {week}\n"
    "هدف: حداقل {target}٪، مجری: {owner}"
)
OKR_REPORT_SHARE = "{percent}٪ از {count} تیکت"
OKR_REPORT_NO_DATA = "بدون داده"
OKR_REPORT_UNFIXED = "🎫 منتظر رفع: {count} تیکت"
OKR_REPORT_WAITING = "🎫 منتظر تایید: {count} تیکت"
OKR_REPORT_UNCONFIRMED = "⚠️ بسته‌شده به دست تیم فنی، بدون تایید فروش یا پشتیبانی: {count} تیکت"
OKR_REPORT_LATE = "⏳ مهلت {count} تیکت گذشته است:"
OKR_REPORT_LATE_LINE = "• {link} {summary}"
OKR_REPORT_PROPOSED = "هدف‌های این گزارش پیشنهادی است و هنوز تایید نشده است."
