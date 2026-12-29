"""Creates the Jira issue of a channel post."""

from __future__ import annotations

from html import escape
from typing import List
from typing import Optional
from typing import Sequence
from typing import Set
from typing import Tuple

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.constants import persian_messages as fa
from jira_telegram_bot.entities.ticketing import Attachment
from jira_telegram_bot.entities.ticketing import ChannelPost
from jira_telegram_bot.entities.ticketing import IssueDraft
from jira_telegram_bot.entities.ticketing import IssueSnapshot
from jira_telegram_bot.entities.ticketing import Ticket
from jira_telegram_bot.entities.ticketing import TicketChannel
from jira_telegram_bot.entities.ticketing import TicketRouting
from jira_telegram_bot.entities.ticketing import TicketStage
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueRejected
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import PeopleDirectoryInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TicketRepositoryInterface
from jira_telegram_bot.use_cases.ticketing.announce_ticket_use_case import AnnounceTicketUseCase
from jira_telegram_bot.use_cases.ticketing.auto_assign_use_case import AutoAssignUseCase
from jira_telegram_bot.use_cases.ticketing.describe_post_use_case import DescribePostUseCase
from jira_telegram_bot.use_cases.ticketing.post_text import hashtags
from jira_telegram_bot.use_cases.ticketing.post_text import hide_passwords
from jira_telegram_bot.use_cases.ticketing.ticket_locks import TicketLocks
from jira_telegram_bot.use_cases.ticketing.ticket_thread import TicketThread

MAX_REJECTIONS = 5
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024


def post_link(channel_id: int, message_id: int) -> str:
    """Return the link of a message in a private channel or supergroup.

    Args:
        channel_id: Chat id with its -100 prefix.
        message_id: Message id.

    Returns:
        A t.me/c link.
    """
    return f"https://t.me/c/{str(channel_id).removeprefix('-100')}/{message_id}"


class CreateTicketUseCase:
    """The post is stored first, so a Jira outage delays a ticket but never loses it."""

    def __init__(
        self,
        routing: TicketRouting,
        tickets: TicketRepositoryInterface,
        tracker: IssueTrackerInterface,
        messenger: MessengerInterface,
        people: PeopleDirectoryInterface,
        describe: DescribePostUseCase,
        announce: AnnounceTicketUseCase,
        thread: TicketThread,
        auto_assign: AutoAssignUseCase,
        locks: TicketLocks,
    ) -> None:
        """Keep the collaborators.

        Args:
            routing: Channels and projects.
            tickets: Ticket store.
            tracker: Jira.
            messenger: Telegram, for files.
            people: Team members.
            describe: Names the issue.
            announce: Tells the thread.
            thread: Thread writer.
            auto_assign: Gives the ticket to whoever the post mentions.
            locks: One lock per ticket.
        """
        self._routing = routing
        self._tickets = tickets
        self._tracker = tracker
        self._messenger = messenger
        self._people = people
        self._describe = describe
        self._announce = announce
        self._thread = thread
        self._auto_assign = auto_assign
        self._locks = locks
        self._in_progress: Set[Tuple[int, int]] = set()

    async def execute(self, post: ChannelPost) -> Optional[Ticket]:
        """Create the ticket of a new post.

        Args:
            post: The post or album.

        Returns:
            The ticket, or None when the post is not a ticket: unknown
            channel, a command, or a post that already has one.
        """
        channel = self._routing.find(post.channel_id)
        if channel is None:
            LOGGER.warning(f"Post in unconfigured channel {post.channel_id} ignored")
            return None
        if post.text.startswith("/"):
            return None
        author = self._people.identify(post.author)
        ticket = Ticket(
            post=post.model_copy(update={"author": author}),
            stage_since=post.sent_at,
            reviewer=author.jira_username or channel.fallback_reviewer,
        )
        if not self._tickets.add(ticket):
            LOGGER.info(f"Post {post.channel_id}/{post.post_id} already has a ticket")
            return None
        return await self._create_issue(ticket, channel, retry=False)

    async def retry_pending(self) -> None:
        """Try again for every post whose issue does not exist yet."""
        for ticket in self._tickets.unresolved():
            channel = self._routing.find(ticket.post.channel_id)
            if ticket.stage is TicketStage.PENDING and ticket.rejected < MAX_REJECTIONS and channel:
                await self._create_issue(ticket, channel, retry=True)

    async def _create_issue(self, ticket: Ticket, channel: TicketChannel, retry: bool) -> Ticket:
        """Create the issue, attach the files and announce it.

        Args:
            ticket: A pending ticket.
            channel: Its channel.
            retry: Whether an earlier attempt may have reached Jira.

        Returns:
            The updated ticket; still pending when Jira failed.
        """
        key = (ticket.post.channel_id, ticket.post.post_id)
        if key in self._in_progress:
            return ticket
        self._in_progress.add(key)
        try:
            if not ticket.summary:
                description = await self._describe.execute(ticket.post.text)
                ticket = self._tickets.update(ticket, **description.model_dump())
            draft = self._draft(ticket, channel)
            try:
                issue = await self._tracker.find_by_source(draft) if retry else None
                issue = issue or await self._tracker.create(draft)
            except Exception as error:
                return await self._failed(ticket, error)
            ticket = self._opened(ticket, issue)
            LOGGER.info(f"{channel.name}: post {ticket.post.post_id} became {issue.key}")
            skipped = await self._attach_files(ticket, issue.key)
            ticket = await self._announce.execute(ticket)
            if skipped:
                await self._thread.say(ticket, fa.TICKET_FILES_SKIPPED.format(files=escape("، ".join(skipped))))
            if ticket.assignee:
                await self._thread.tell(
                    ticket.assignee,
                    fa.TICKET_ASSIGNED_DIRECT.format(
                        link=self._thread.link(issue.key),
                        summary=escape(ticket.summary),
                    ),
                )
            async with self._locks.of(ticket):
                current = self._tickets.get(*key)
                return await self._auto_assign.execute(current, ticket.post.text, None)
        finally:
            self._in_progress.discard(key)

    def _opened(self, ticket: Ticket, issue: IssueSnapshot) -> Ticket:
        """Store the new issue on its ticket.

        Args:
            ticket: The pending ticket.
            issue: The issue as created.

        Returns:
            The open ticket.
        """
        return self._tickets.update(
            ticket,
            issue_key=issue.key,
            summary=issue.summary,
            issue_type=issue.issue_type,
            status=issue.status,
            stage=TicketStage.OPEN,
            assignee=issue.assignee,
            due_date=issue.due_date,
        )

    async def _failed(self, ticket: Ticket, error: Exception) -> Ticket:
        """Keep the ticket for the next run; give up only when Jira keeps refusing it.

        Args:
            ticket: The pending ticket.
            error: What went wrong.

        Returns:
            The updated ticket.
        """
        post = f"{ticket.post.channel_id}/{ticket.post.post_id}"
        if not isinstance(error, IssueRejected):
            LOGGER.error(f"Issue for post {post} not created yet, tried again on the next run: {error}")
            return ticket
        ticket = self._tickets.update(ticket, rejected=ticket.rejected + 1)
        LOGGER.error(f"Jira refused the issue for post {post}, {ticket.rejected} of {MAX_REJECTIONS}: {error}")
        forward = self._tickets.forward_of(ticket.post.channel_id, ticket.post.message_ids)
        if ticket.rejected == MAX_REJECTIONS and forward:
            ticket = self._tickets.update(ticket, group_id=forward[0], thread_id=forward[1])
            await self._thread.say(ticket, fa.TICKET_CREATE_FAILED)
        return ticket

    def _draft(self, ticket: Ticket, channel: TicketChannel) -> IssueDraft:
        """Build the issue of a post.

        Args:
            ticket: The ticket.
            channel: Its channel.

        Returns:
            The draft.
        """
        link = post_link(ticket.post.channel_id, ticket.post.post_id)
        poster = ticket.post.author.jira_username or ticket.post.author.display_name
        parts = [
            f"h3. Original Message from User:\n{hide_passwords(ticket.post.text) or fa.TICKET_NO_TEXT}",
            f"h3. Telegram Channel Post:\n{link}\nChannel: {channel.name}\nPosted by: {poster or 'unknown'}",
        ]
        return IssueDraft(
            project_key=channel.project_key,
            issue_type=ticket.issue_type,
            summary=ticket.summary,
            description="\n\n".join(parts),
            labels=self._routing.labels_for(channel) + hashtags(ticket.post.text),
            reporter=ticket.post.author.jira_username,
            assignee=channel.default_assignee,
            source_link=link,
            posted_at=ticket.post.sent_at,
        )

    async def _attach_files(self, ticket: Ticket, issue_key: str) -> List[str]:
        """Copy the files of the post to the issue.

        Args:
            ticket: The ticket.
            issue_key: Its issue.

        Returns:
            Names of the files that could not be copied.
        """
        return await copy_attachments(self._messenger, self._tracker, issue_key, ticket.post.attachments)


async def copy_attachments(
    messenger: MessengerInterface,
    tracker: IssueTrackerInterface,
    issue_key: str,
    attachments: Sequence[Attachment],
) -> List[str]:
    """Copy files from Telegram to an issue; one failure does not stop the rest.

    Args:
        messenger: Telegram.
        tracker: Jira.
        issue_key: Target issue.
        attachments: Files to copy.

    Returns:
        Names of the files that were not copied. Telegram lets bots download
        at most 20 MB.
    """
    skipped = []
    for attachment in attachments:
        if attachment.size > MAX_DOWNLOAD_BYTES:
            LOGGER.warning(f"{attachment.filename} is over Telegram's 20 MB limit; not attached to {issue_key}")
            skipped.append(attachment.filename)
            continue
        try:
            content = await messenger.download(attachment.file_id)
            await tracker.attach(issue_key, attachment.filename, content)
        except Exception as error:
            LOGGER.error(f"Could not attach {attachment.filename} to {issue_key}: {error}")
            skipped.append(attachment.filename)
    return skipped
