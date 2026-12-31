"""Jira Server as the issue tracker."""

from __future__ import annotations

import asyncio
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from io import BytesIO
from typing import Any
from typing import Callable
from typing import Dict
from typing import List
from typing import Optional
from typing import Sequence

from jira import JIRA
from jira import Issue
from jira import JIRAError
from requests import RequestException

from jira_telegram_bot import LOGGER
from jira_telegram_bot.entities.status_change import StatusChange
from jira_telegram_bot.entities.ticketing import IssueComment
from jira_telegram_bot.entities.ticketing import IssueDraft
from jira_telegram_bot.entities.ticketing import IssueSnapshot
from jira_telegram_bot.entities.ticketing import TicketHistory
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueRejected
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.interfaces.ticketing import TransitionUnavailable
from jira_telegram_bot.utils.fix_time_given import fix_time_given_at
from jira_telegram_bot.utils.fix_time_given import fix_time_note
from jira_telegram_bot.utils.status_actor import status_actor

ROOT_CAUSE = "customfield_10601"
TARGET_END = "customfield_10110"
FIELDS = f"summary,status,issuetype,assignee,duedate,comment,description,{ROOT_CAUSE}"
DONE_CATEGORY = "done"
REJECTIONS = (400, 403, 404)
JIRA_TIME = "%Y-%m-%dT%H:%M:%S.%f%z"


class JiraIssueTracker(IssueTrackerInterface):
    """The jira library blocks, so every call runs in a thread."""

    def __init__(self, client: JIRA, base_url: str) -> None:
        """Keep the connection.

        Args:
            client: An authenticated client.
            base_url: Address people open in the browser.
        """
        self._jira = client
        self._base_url = base_url.rstrip("/")

    async def create(self, draft: IssueDraft) -> IssueSnapshot:
        """Create an issue; see the port."""
        fields: Dict[str, Any] = {
            "project": {"key": draft.project_key},
            "issuetype": {"name": draft.issue_type},
            "summary": draft.summary,
            "description": draft.description,
            "labels": list(dict.fromkeys(draft.labels)),
        }
        if draft.reporter:
            fields["reporter"] = {"name": draft.reporter}
        if draft.assignee:
            fields["assignee"] = {"name": draft.assignee}
        try:
            issue = await self._run(self._jira.create_issue, fields=fields)
        except JIRAError as error:
            refused = [name for name in ("reporter", "assignee") if name in fields and self._names(error, name)]
            if error.status_code in REJECTIONS and not refused:
                raise IssueRejected(self._reason(error)) from error
            if error.status_code != 400:
                raise
            LOGGER.warning(f"Jira refused {', '.join(refused)} on a {draft.project_key} ticket; created without")
            for name in refused:
                del fields[name]
            return await self._create_plain(fields)
        return await self.get(issue.key)

    async def _create_plain(self, fields: Dict[str, Any]) -> IssueSnapshot:
        """Create an issue without the people Jira refused."""
        try:
            issue = await self._run(self._jira.create_issue, fields=fields)
        except JIRAError as error:
            if error.status_code in REJECTIONS:
                raise IssueRejected(self._reason(error)) from error
            raise
        return await self.get(issue.key)

    async def find_by_source(self, draft: IssueDraft) -> Optional[IssueSnapshot]:
        """Find an issue whose creation answer was lost; see the port."""
        days = (datetime.now(timezone.utc) - draft.posted_at).days + 2
        jql = f'project = "{draft.project_key}" AND labels = "{draft.labels[0]}" AND created >= -{days}d'
        issues = await self._run(self._jira.search_issues, jql, maxResults=False, fields=FIELDS)
        for issue in issues:
            if draft.source_link in (issue.fields.description or "").split():
                return self._snapshot(issue)
        return None

    async def get(self, issue_key: str) -> IssueSnapshot:
        """Return an issue; see the port."""
        return self._snapshot(await self._run(self._jira.issue, issue_key, fields=FIELDS))

    async def updated_within(self, project_keys: Sequence[str], label: str, minutes: int) -> List[IssueSnapshot]:
        """Return changed issues; see the port."""
        projects = ", ".join(f'"{key}"' for key in project_keys)
        jql = f'project in ({projects}) AND labels = "{label}" AND updated >= "-{minutes}m"'
        issues = await self._run(self._jira.search_issues, jql, maxResults=False, fields=FIELDS)
        return [self._snapshot(issue) for issue in issues]

    async def histories(self, project_keys: Sequence[str], label: str, since: datetime) -> List[TicketHistory]:
        """Return status histories; see the port.

        JQL reads a date in the timezone of the Jira account, so a day more is
        asked for and the rest is dropped here.
        """
        projects = ", ".join(f'"{key}"' for key in project_keys)
        first_day = (since - timedelta(days=1)).date().isoformat()
        jql = f'project in ({projects}) AND labels = "{label}" AND created >= "{first_day}" ORDER BY created'
        issues = await self._run(
            self._jira.search_issues,
            jql,
            maxResults=False,
            fields="summary,status,created,assignee,comment",
            expand="changelog",
        )
        ticket_bot = await self._run(self._jira.current_user, "name")
        found = [self._history(issue, ticket_bot) for issue in issues]
        return [ticket for ticket in found if ticket.created_at >= since]

    async def revise(self, issue_key: str, before: IssueDraft, after: IssueDraft) -> Optional[IssueSnapshot]:
        """Rewrite an issue; see the port. A summary or label changed by hand stays."""
        issue = await self._run(self._jira.issue, issue_key, fields="summary,description,labels")
        if _plain(issue.fields.description) != _plain(before.description):
            return None
        kept = [label for label in issue.fields.labels if label not in before.labels]
        fields = {"description": after.description, "labels": list(dict.fromkeys(after.labels + kept))}
        if issue.fields.summary == before.summary:
            fields["summary"] = after.summary
        await self._run(issue.update, fields=fields)
        return await self.get(issue_key)

    async def attach(self, issue_key: str, filename: str, content: bytes) -> None:
        """Attach a file; see the port."""
        await self._run(self._jira.add_attachment, issue=issue_key, attachment=BytesIO(content), filename=filename)

    async def add_comment(self, issue_key: str, body: str) -> str:
        """Add a comment; see the port."""
        return str((await self._run(self._jira.add_comment, issue_key, body)).id)

    async def edit_comment(self, issue_key: str, comment_id: str, body: str) -> None:
        """Edit a comment; see the port."""
        comment = await self._run(self._jira.comment, issue_key, comment_id)
        await self._run(comment.update, body=body)

    async def assign(self, issue_key: str, jira_username: str) -> None:
        """Assign an issue; see the port."""
        await self._run(self._put_assignee, issue_key, jira_username)

    def _put_assignee(self, issue_key: str, jira_username: str) -> None:
        """Send the exact username; the library's own method settles for a similar one."""
        url = self._jira._get_latest_url(f"issue/{issue_key}/assignee")
        self._jira._session.put(url, json={"name": jira_username})

    async def set_due_date(self, issue_key: str, due_date: str, given_at: Optional[datetime] = None) -> None:
        """Set Due Date, and Target end where the issue has it: the team keeps the two equal.

        When the time was given goes into a comment of the same request.
        """
        meta = await self._run(self._jira.editmeta, issue_key)
        fields = {name: due_date for name in ("duedate", TARGET_END) if name in meta["fields"]}
        issue = await self._run(self._jira.issue, issue_key, fields="summary")
        noted = given_at is not None and "comment" in meta["fields"]
        update = {"comment": [{"add": {"body": fix_time_note(given_at)}}]} if noted else None
        await self._run(issue.update, fields=fields, update=update)

    async def add_to_active_sprint(self, issue_key: str, board_id: int) -> Optional[str]:
        """Add an issue to the active sprint; see the port.

        Boards here have sprints of the same name, and a board also lists
        those of other boards it shares issues with. Only its own count, by
        id; of several active ones, the latest.
        """
        listed = await self._run(self._jira.sprints, board_id, state="active", maxResults=False)
        own = [sprint for sprint in listed if sprint.originBoardId == board_id]
        if not own:
            return None
        sprint = max(own, key=lambda candidate: candidate.id)
        await self._run(self._jira.add_issues_to_sprint, sprint.id, [issue_key])
        return sprint.name

    async def move(self, issue_key: str, statuses: Sequence[str]) -> str:
        """Move an issue; see the port.

        Matched by target status. Transition names are free text: here the
        one into Review is called "QC" and the one into Done "Completed".
        """
        transitions = await self._run(self._jira.transitions, issue_key)
        by_target = {transition["to"]["name"].lower(): transition for transition in transitions}
        for status in statuses:
            transition = by_target.get(status.lower())
            if transition:
                await self._run(self._jira.transition_issue, issue_key, transition["id"])
                return transition["to"]["name"]
        raise TransitionUnavailable(f"{issue_key} cannot reach {', '.join(statuses)}; offered: {', '.join(by_target)}")

    async def root_causes(self, issue_key: str) -> Dict[str, str]:
        """Return the options Jira offers on this issue; see the port."""
        meta = await self._run(self._jira.editmeta, issue_key)
        field = meta["fields"].get(ROOT_CAUSE) or {}
        return {str(option["id"]): option["value"] for option in field.get("allowedValues", [])}

    async def set_root_cause(self, issue_key: str, option_id: str) -> None:
        """Select a root cause; see the port."""
        issue = await self._run(self._jira.issue, issue_key, fields="summary")
        await self._run(issue.update, fields={ROOT_CAUSE: {"id": option_id}})

    def link(self, issue_key: str) -> str:
        """Return the browser link; see the port."""
        return f"{self._base_url}/browse/{issue_key}"

    @staticmethod
    async def _run(call: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run a blocking call in a thread and tell a refusal from an outage."""
        try:
            return await asyncio.to_thread(call, *args, **kwargs)
        except JIRAError as error:
            if error.status_code in range(400, 500) and error.status_code not in (408, 429):
                raise
            raise TrackerUnavailable(f"Jira answered {error.status_code}") from error
        except RequestException as error:
            raise TrackerUnavailable(f"Jira unreachable: {type(error).__name__}") from error

    @staticmethod
    def _names(error: JIRAError, field: str) -> bool:
        """Return whether a validation error is about a field."""
        return field in JiraIssueTracker._reason(error).lower()

    @staticmethod
    def _reason(error: JIRAError) -> str:
        """Return what Jira said about an error."""
        return getattr(error.response, "text", "") or error.text or str(error.status_code)

    @staticmethod
    def _history(issue: Issue, ticket_bot: str) -> TicketHistory:
        """Convert the changelog of an issue."""
        moves = [
            StatusChange(
                issue_key=issue.key,
                from_status=item.fromString,
                to_status=item.toString,
                changed_at=datetime.strptime(entry.created, JIRA_TIME),
                changed_by=getattr(getattr(entry, "author", None), "name", None),
                actor=status_actor(issue, entry, ticket_bot),
                project=issue.key.rsplit("-", 1)[0],
            )
            for entry in issue.changelog.histories
            for item in entry.items
            if item.field == "status"
        ]
        given_at = fix_time_given_at(issue, ticket_bot)
        return TicketHistory(
            key=issue.key,
            summary=issue.fields.summary,
            status=issue.fields.status.name,
            created_at=datetime.strptime(issue.fields.created, JIRA_TIME),
            moves=sorted(moves, key=lambda move: move.changed_at),
            fix_time_given_at=datetime.strptime(given_at, JIRA_TIME) if given_at else None,
        )

    @staticmethod
    def _snapshot(issue: Issue) -> IssueSnapshot:
        """Convert a Jira issue."""
        fields = issue.fields
        cause = getattr(fields, ROOT_CAUSE, None)
        comments = getattr(getattr(fields, "comment", None), "comments", [])
        return IssueSnapshot(
            key=issue.key,
            summary=fields.summary,
            issue_type=fields.issuetype.name,
            status=fields.status.name,
            done=fields.status.statusCategory.key == DONE_CATEGORY,
            assignee=fields.assignee.name if fields.assignee else None,
            due_date=fields.duedate,
            root_cause=cause.value if cause else None,
            comments=sorted(
                (
                    IssueComment(
                        comment_id=int(comment.id),
                        author=getattr(getattr(comment, "author", None), "name", "") or "unknown",
                        author_name=getattr(getattr(comment, "author", None), "displayName", "") or "Jira",
                        body=comment.body or "",
                        created_at=datetime.strptime(comment.created, JIRA_TIME),
                    )
                    for comment in comments
                ),
                key=lambda comment: comment.comment_id,
            ),
        )


def _plain(text: Optional[str]) -> str:
    """Drop the differences Jira itself makes to line ends and trailing spaces."""
    return "\n".join(line.rstrip() for line in (text or "").splitlines()).strip()
