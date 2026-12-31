"""In-memory stand-ins for Jira, Telegram, the team list and the decision model."""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
from typing import Any
from typing import Dict
from typing import List

from jira_telegram_bot.entities.ticketing import Decision
from jira_telegram_bot.entities.ticketing import DecisionAnswer
from jira_telegram_bot.entities.ticketing import IssueComment
from jira_telegram_bot.entities.ticketing import IssueSnapshot
from jira_telegram_bot.entities.ticketing import QuestionKind
from jira_telegram_bot.entities.user_config import UserConfig
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionError
from jira_telegram_bot.use_cases.interfaces.ticketing import DecisionModelInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueRejected
from jira_telegram_bot.use_cases.interfaces.ticketing import IssueTrackerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import MessengerInterface
from jira_telegram_bot.use_cases.interfaces.ticketing import TrackerUnavailable
from jira_telegram_bot.use_cases.interfaces.ticketing import TransitionUnavailable

SUPPORT_CHANNEL, SUPPORT_GROUP = -1001, -1002
SOCIAL_CHANNEL, SOCIAL_GROUP = -1003, -1004
POSTER, DEVELOPER, MANAGER, STRANGER = 11, 12, 13, 99

USERS = {
    "Support205": UserConfig(jira_username="support205", telegram_username="Support205", telegram_user_chat_id=POSTER),
    "Devel": UserConfig(jira_username="dev", telegram_username="Devel", telegram_user_chat_id=DEVELOPER),
    "Boss": UserConfig(jira_username="boss", telegram_username="Boss", telegram_user_chat_id=MANAGER),
}

# Read from PARSCHAT on 2026-12-29. Done is reachable only from Review.
WORKFLOW = {
    "Backlog": {"To Do", "In Progress", "Review", "Cancel"},
    "To Do": {"Backlog", "In Progress", "Review", "Cancel"},
    "In Progress": {"Backlog", "Review", "Cancel"},
    "Review": {"Backlog", "To Do", "In Progress", "Done", "Cancel"},
    "Done": {"Backlog", "Review", "Cancel"},
}
CAUSES = {"10306": "Implementation Error", "10307": "Environment / Config"}


class FakeUsers:
    """Only the call the directory makes."""

    def get_all_user_configs(self) -> Dict[str, UserConfig]:
        return USERS


class FakeTracker(IssueTrackerInterface):
    """Jira with one workflow; ``down`` makes every write fail."""

    def __init__(self) -> None:
        self.issues: Dict[str, IssueSnapshot] = {}
        self.drafts: List[Any] = []
        self.files: List[Any] = []
        self.down = False
        self.rejecting = False
        self.rewritten = False
        self.refuses_dates = False
        self.sprint = "S-1"
        self.planned: List[Any] = []
        self.given: List[Any] = []
        self.past: List[Any] = []

    def _write(self) -> None:
        if self.down:
            raise TrackerUnavailable("504")

    def change(self, key: str, **changes: Any) -> None:
        self.issues[key] = self.issues[key].model_copy(update=changes)

    async def create(self, draft):
        self._write()
        if self.rejecting:
            raise IssueRejected("summary is required")
        self.drafts.append(draft)
        key = f"{draft.project_key}-{len(self.drafts)}"
        self.issues[key] = IssueSnapshot(
            key=key,
            summary=draft.summary,
            issue_type=draft.issue_type,
            status="Backlog",
            done=False,
            assignee=draft.assignee,
        )
        return self.issues[key]

    async def find_by_source(self, draft):
        for number, known in enumerate(self.drafts, start=1):
            if known.source_link == draft.source_link:
                return self.issues[f"{draft.project_key}-{number}"]
        return None

    async def get(self, issue_key):
        self._write()
        return self.issues[issue_key]

    async def updated_within(self, project_keys, label, minutes):
        self._write()
        return list(self.issues.values())

    async def histories(self, project_keys, label, since):
        self._write()
        return [ticket for ticket in self.past if ticket.created_at >= since]

    async def revise(self, issue_key, before, after):
        self._write()
        if self.rewritten:
            return None
        self.drafts[int(issue_key.rsplit("-", 1)[1]) - 1] = after
        self.change(issue_key, summary=after.summary)
        return self.issues[issue_key]

    async def attach(self, issue_key, filename, content):
        self._write()
        self.files.append((issue_key, filename, content))

    async def add_comment(self, issue_key, body):
        return self.comment(issue_key, "botaccount", body)

    def comment(self, issue_key: str, author: str, body: str) -> str:
        self._write()
        comments = self.issues[issue_key].comments
        number = 1 + sum(len(issue.comments) for issue in self.issues.values())
        comment = IssueComment(
            comment_id=number,
            author=author,
            author_name=author,
            body=body,
            created_at=datetime.now(timezone.utc),
        )
        self.change(issue_key, comments=[*comments, comment])
        return str(number)

    async def edit_comment(self, issue_key, comment_id, body):
        comments = [
            comment.model_copy(update={"body": body}) if str(comment.comment_id) == comment_id else comment
            for comment in self.issues[issue_key].comments
        ]
        self.change(issue_key, comments=comments)

    async def assign(self, issue_key, jira_username):
        self._write()
        self.change(issue_key, assignee=jira_username)

    async def set_due_date(self, issue_key, due_date, given_at=None):
        self._write()
        if self.refuses_dates:
            raise ValueError("400")
        self.change(issue_key, due_date=due_date)
        self.given.append(given_at)

    async def add_to_active_sprint(self, issue_key, board_id):
        self._write()
        if self.sprint:
            self.planned.append((issue_key, board_id, self.sprint))
        return self.sprint

    async def move(self, issue_key, statuses):
        self._write()
        reachable = WORKFLOW[self.issues[issue_key].status]
        for status in statuses:
            if status in reachable:
                self.change(issue_key, status=status, done=status in ("Done", "Cancel"))
                return status
        raise TransitionUnavailable(issue_key)

    async def root_causes(self, issue_key):
        return CAUSES if self.issues[issue_key].issue_type == "Bug" else {}

    async def set_root_cause(self, issue_key, option_id):
        self._write()
        self.change(issue_key, root_cause=CAUSES[option_id])

    def link(self, issue_key):
        return f"https://jira/browse/{issue_key}"


class FakeMessenger(MessengerInterface):
    """Keeps what was sent."""

    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []
        self.direct: List[Any] = []

    async def send(self, chat_id, text, reply_to=None, buttons=()):
        self.sent.append({"chat": chat_id, "text": text, "reply_to": reply_to, "buttons": list(buttons)})
        return 9000 + len(self.sent)

    async def send_direct(self, telegram_id, text):
        self.direct.append((telegram_id, text))
        return True

    async def download(self, file_id):
        return file_id.encode()


class FakeDecisions(DecisionModelInterface):
    """Answers yes/no with ``probability`` and takes the preset or first choice."""

    def __init__(self) -> None:
        self.probability = 0.0
        self.answers: Dict[str, float] = {"waiting": 0.0}
        self.choices: Dict[str, str] = {}
        self.states: List[Dict[str, Any]] = []
        self.down = False

    async def decide(self, state, questions):
        if self.down:
            raise DecisionError("all routes failed")
        self.states.append(state)
        answers = {
            name: DecisionAnswer(confidence=self.answers.get(name, self.probability))
            if question.kind is QuestionKind.YES_NO
            else DecisionAnswer(choice=self.choices.get(name, next(iter(question.options))), confidence=1)
            for name, question in questions.items()
        }
        return Decision(route="fake", answers=answers)
