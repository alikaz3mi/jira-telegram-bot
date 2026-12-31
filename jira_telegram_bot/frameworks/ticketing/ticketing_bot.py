"""Connects Telegram updates and the scheduler to the use cases."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Dict
from typing import List

from telegram import BotCommandScopeAllChatAdministrators
from telegram import BotCommandScopeAllGroupChats
from telegram import BotCommandScopeAllPrivateChats
from telegram import LinkPreviewOptions
from telegram import Message
from telegram import Update
from telegram.error import TelegramError
from telegram.ext import Application
from telegram.ext import CallbackQueryHandler
from telegram.ext import ContextTypes
from telegram.ext import MessageHandler
from telegram.ext import MessageReactionHandler
from telegram.ext import filters

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.frameworks.scheduler.ap_scheduler_service import APSchedulerService
from jira_telegram_bot.frameworks.ticketing.report_schedule import ReportSchedule
from jira_telegram_bot.frameworks.ticketing.review_schedule import ReviewSchedule
from jira_telegram_bot.frameworks.ticketing.telegram_updates import channel_post_of
from jira_telegram_bot.frameworks.ticketing.telegram_updates import channel_reply_of
from jira_telegram_bot.frameworks.ticketing.telegram_updates import post_copy_of
from jira_telegram_bot.frameworks.ticketing.telegram_updates import person_of
from jira_telegram_bot.frameworks.ticketing.telegram_updates import reaction_of
from jira_telegram_bot.frameworks.ticketing.telegram_updates import thread_message_of
from jira_telegram_bot.use_cases.ticketing.catch_up_jira_use_case import CatchUpJiraUseCase
from jira_telegram_bot.use_cases.ticketing.create_ticket_use_case import CreateTicketUseCase
from jira_telegram_bot.use_cases.ticketing.edit_post_use_case import EditPostUseCase
from jira_telegram_bot.use_cases.ticketing.estimate_use_case import EstimateUseCase
from jira_telegram_bot.use_cases.ticketing.handle_command_use_case import HandleCommandUseCase
from jira_telegram_bot.use_cases.ticketing.hear_resolution_use_case import HearResolutionUseCase
from jira_telegram_bot.use_cases.ticketing.link_thread_use_case import LinkThreadUseCase
from jira_telegram_bot.use_cases.ticketing.private_chat_use_case import PrivateChatUseCase
from jira_telegram_bot.use_cases.ticketing.record_thread_message_use_case import RecordThreadMessageUseCase
from jira_telegram_bot.use_cases.ticketing.resolve_ticket_use_case import REASON_CALLBACK
from jira_telegram_bot.use_cases.ticketing.sync_jira_use_case import SyncJiraUseCase

ALBUM_WAIT_SECONDS = 3
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
SYNC_MINUTES = 1
ALLOWED_UPDATES = [
    Update.CHANNEL_POST,
    Update.EDITED_CHANNEL_POST,
    Update.MESSAGE,
    Update.EDITED_MESSAGE,
    Update.CALLBACK_QUERY,
    Update.MESSAGE_REACTION,
]


class TicketingBot:
    """Holds no business rule: every update goes to one use case."""

    def __init__(
        self,
        application: Application,
        scheduler: APSchedulerService,
        create: CreateTicketUseCase,
        edit_post: EditPostUseCase,
        link_thread: LinkThreadUseCase,
        record: RecordThreadMessageUseCase,
        command: HandleCommandUseCase,
        catch_up: CatchUpJiraUseCase,
        sync: SyncJiraUseCase,
        reviews: ReviewSchedule,
        estimate: EstimateUseCase,
        private_chat: PrivateChatUseCase,
        resolution: HearResolutionUseCase,
        report: ReportSchedule,
    ) -> None:
        """Register the handlers.

        Args:
            application: Telegram application of the ticket bot.
            scheduler: Job scheduler.
            create: Creates tickets.
            edit_post: Follows edited posts.
            link_thread: Connects threads.
            record: Mirrors messages.
            command: Runs commands.
            catch_up: Repeats what Jira did not take.
            sync: Reads Jira.
            reviews: The scheduled runs.
            estimate: Promised times.
            private_chat: Answers private messages.
            resolution: Follows reactions.
            report: The weekly key result report.
        """
        self.application = application
        self._scheduler = scheduler
        self._create = create
        self._edit_post = edit_post
        self._link_thread = link_thread
        self._record = record
        self._command = command
        self._catch_up = catch_up
        self._sync = sync
        self._reviews = reviews
        self._estimate = estimate
        self._private_chat = private_chat
        self._resolution = resolution
        self._report = report
        self._albums: Dict[str, List[Message]] = defaultdict(list)
        self._sync_running = asyncio.Lock()
        self._menu_published = False
        application.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST, self.on_channel_post))
        application.add_handler(MessageHandler(filters.UpdateType.EDITED_CHANNEL_POST, self.on_edited_post))
        application.add_handler(
            MessageHandler(filters.UpdateType.MESSAGE & filters.ChatType.GROUPS, self.on_group_message),
        )
        application.add_handler(
            MessageHandler(filters.UpdateType.EDITED_MESSAGE & filters.ChatType.GROUPS, self.on_edited_message),
        )
        application.add_handler(MessageHandler(filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE, self.on_private))
        application.add_handler(CallbackQueryHandler(self.on_reason, pattern=f"^{REASON_CALLBACK}:"))
        application.add_handler(
            MessageReactionHandler(self.on_reaction, message_reaction_types=MessageReactionHandler.MESSAGE_REACTION_UPDATED),
        )
        application.add_error_handler(self.on_error)
        application.post_init = self.start_jobs
        application.post_stop = self.stop_jobs

    def run(self) -> None:
        """Poll Telegram until stopped. Polling needs no public address."""
        self.application.run_polling(allowed_updates=ALLOWED_UPDATES, drop_pending_updates=False)

    async def start_jobs(self, application: Application) -> None:
        """Schedule the Jira sync, one reminder run per channel and the weekly report.

        Args:
            application: The initialised application.
        """
        webhook = await application.bot.get_webhook_info()
        if webhook.url:
            LOGGER.warning(f"Polling replaces the webhook {webhook.url}; stop the deployment behind it")
        await self._publish_menu()
        await self._scheduler.schedule_recurring_job(self.sync_job, SYNC_MINUTES, "ticketing-sync")
        await self._reviews.start()
        await self._report.start()
        await self._scheduler.start_scheduler()

    async def _publish_menu(self) -> None:
        """Replace the command menu, once; the sync job calls again after a failure.

        Telegram keeps an old menu until told otherwise.
        """
        if self._menu_published:
            return
        bot = self.application.bot
        try:
            await bot.set_my_commands(fa.TICKET_MENU, scope=BotCommandScopeAllGroupChats())
            await bot.set_my_commands(fa.TICKET_PRIVATE_MENU, scope=BotCommandScopeAllPrivateChats())
            await bot.delete_my_commands(scope=BotCommandScopeAllChatAdministrators())
            await bot.delete_my_commands()
        except TelegramError as error:
            LOGGER.warning(f"Command menu not updated, tried again on the next run: {error}")
            return
        self._menu_published = True
        LOGGER.info("Command menu updated")

    async def stop_jobs(self, application: Application) -> None:
        """Stop the scheduler.

        Args:
            application: The stopping application.
        """
        await self._scheduler.stop_scheduler()

    async def sync_job(self) -> None:
        """Retry unfinished tickets and read Jira, unless the last run still works on it."""
        if self._sync_running.locked():
            return
        async with self._sync_running:
            await self._publish_menu()
            try:
                await self._estimate.notify_due()
            except Exception as error:
                LOGGER.error(f"Promised times could not be checked: {error}", exc_info=True)
            try:
                await self._create.retry_pending()
                await self._catch_up.execute()
                await self._sync.execute()
            except Exception as error:
                LOGGER.error(f"Jira sync failed, retried in {SYNC_MINUTES} min: {error}")

    async def on_channel_post(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Create a ticket; the messages of an album are collected first."""
        message = update.channel_post
        if message.reply_to_message and await self._record.reply_in_channel(channel_reply_of(message)):
            return
        if message.media_group_id is None:
            await self._create.execute(channel_post_of([message]))
            return
        album = self._albums[message.media_group_id]
        album.append(message)
        if len(album) == 1:
            context.application.create_task(self._create_from_album(message.media_group_id), update=update)

    async def on_edited_post(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Update the ticket, or the album that is still being collected."""
        message = update.edited_channel_post
        if message.media_group_id in self._albums:
            album = self._albums[message.media_group_id]
            album[:] = [message if known.message_id == message.message_id else known for known in album]
            return
        if not await self._record.edit(channel_reply_of(message)):
            await self._edit_post.execute(channel_post_of([message]))

    async def _create_from_album(self, media_group_id: str) -> None:
        """Wait for the rest of an album, then create its ticket."""
        await asyncio.sleep(ALBUM_WAIT_SECONDS)
        await self._create.execute(channel_post_of(self._albums.pop(media_group_id)))

    async def on_group_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Connect a forwarded post, run a command, or mirror a message."""
        message = update.message
        copy = post_copy_of(message)
        if copy:
            await self._link_thread.execute(copy)
            return
        root = post_copy_of(message.reply_to_message)
        if root:
            await self._link_thread.execute(root)
        thread_message = thread_message_of(message)
        if not await self._command.execute(thread_message, context.bot.username):
            await self._record.execute(thread_message)

    async def on_private(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Answer in a private chat."""
        message = update.message
        answer = self._private_chat.execute(message.text or "", person_of(message.from_user))
        await message.reply_text(answer, parse_mode="HTML", link_preview_options=NO_PREVIEW)

    async def on_edited_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Update the mirrored comment."""
        await self._record.edit(thread_message_of(update.edited_message))

    async def on_reason(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Pass a tapped reason on; the use case checks who tapped."""
        query = update.callback_query
        await query.answer()
        _, option_id, issue_key = query.data.split(":", 2)
        await self._command.choose_reason(issue_key, option_id, person_of(query.from_user))

    async def on_reaction(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Pass on the emoji somebody added. Telegram sends these only to an admin of the group."""
        reaction = reaction_of(update.message_reaction)
        if reaction.text:
            await self._resolution.react(reaction)

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Log what a handler could not deal with."""
        LOGGER.error(f"Update failed: {context.error}", exc_info=context.error)
