"""Finding Jira users the bot does not know yet."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "sync_jira_users",
    Path(__file__).resolve().parents[3] / "scripts" / "helpers" / "sync_jira_users.py",
)
sync = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sync)


def _u(name, display="", email=None, active=True):
    return {"name": name, "display_name": display, "email": email, "active": active}


class TestFindMissing(unittest.TestCase):
    def test_lists_only_new_active_real_people(self):
        jira = [
            _u("a_kazemi"),                      # known
            _u("A_Heravi"),                      # known, other case
            _u("new_dev", "New Dev", "n@x.com"),
            _u("old_dev", active=False),
            _u("admin", "Jira Admin"),
            _u("parschatai_support204"),
            _u("z_ghamari"),                     # departed
            _u("naeem.mohammadi"),               # departed
        ]

        missing = sync.find_missing(jira, ["a_kazemi", "a_heravi"])

        self.assertEqual([u["name"] for u in missing], ["new_dev"])

    def test_extra_exclusions(self):
        missing = sync.find_missing([_u("x_y")], [], ["X_Y"])

        self.assertEqual(missing, [])


class TestAddUsers(unittest.TestCase):
    def test_adds_without_a_telegram_identity_and_keeps_existing(self):
        config = {"alikaz3mi": {"jira_username": "a_kazemi"}}

        sync.add_users(config, [_u("new_dev", "New Dev", "n@x.com")])

        self.assertEqual(config["alikaz3mi"], {"jira_username": "a_kazemi"})
        added = config["new_dev"]
        self.assertEqual(added["jira_username"], "new_dev")
        self.assertEqual(added["email"], "n@x.com")
        self.assertIsNone(added["telegram_user_chat_id"])
        json.dumps(added)  # serialisable


if __name__ == "__main__":
    unittest.main()
