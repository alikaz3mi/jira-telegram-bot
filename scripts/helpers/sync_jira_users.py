#!/usr/bin/env python3
"""List Jira users missing from user_config.json, and optionally add them.

Dry-run by default. With --apply the missing people are added without a
Telegram chat id (the bot skips them until one is filled in), after a
timestamped backup of the file. Read-only against Jira.

Usage:
    python scripts/helpers/sync_jira_users.py --config path/to/user_config.json
    python scripts/helpers/sync_jira_users.py --config path/to/user_config.json --apply
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict
from typing import Iterable
from typing import List

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Left the company: never listed, never added.
DEPARTED = {
    "z_ghamari",
    "naeem_mohammadi",
    "naeem.mohammadi",
    "n_emamdadi",
    "emamdadi",
}
SERVICE_NAMES = {"admin"}
SERVICE_PREFIXES = ("parschatai_support", "svc_", "system")


def is_service_account(username: str, display_name: str = "") -> bool:
    lowered = username.lower()
    return (
        lowered in SERVICE_NAMES
        or lowered.startswith(SERVICE_PREFIXES)
        or "jira admin" in display_name.lower()
    )


def find_missing(
    jira_users: Iterable[dict],
    existing_usernames: Iterable[str],
    extra_excluded: Iterable[str] = (),
) -> List[dict]:
    """Active Jira users that user_config does not know yet.

    Args:
        jira_users: Dicts with name, display_name, email, active
        existing_usernames: jira_username values already in user_config
        extra_excluded: More usernames to leave out

    Returns:
        The missing users, sorted by username.
    """
    known = {name.lower() for name in existing_usernames}
    skipped = DEPARTED | {name.lower() for name in extra_excluded}
    missing = {}
    for user in jira_users:
        name = (user.get("name") or "").strip()
        if not name or not user.get("active", True):
            continue
        lowered = name.lower()
        if lowered in known or lowered in skipped:
            continue
        if is_service_account(name, user.get("display_name") or ""):
            continue
        missing[lowered] = user
    return [missing[key] for key in sorted(missing)]


def add_users(config: Dict[str, dict], users: Iterable[dict]) -> Dict[str, dict]:
    """Add entries keyed by Jira username, with no Telegram identity yet."""
    from jira_telegram_bot.entities.user_config import UserConfig

    for user in users:
        entry = UserConfig(jira_username=user["name"], email=user.get("email"))
        config[user["name"]] = entry.model_dump(mode="json")
    return config


def fetch_jira_users() -> List[dict]:
    """Every user Jira will list, through the bot's own Jira settings."""
    from jira_telegram_bot.settings.jira_settings import JiraConnectionSettings
    from jira_telegram_bot.settings.jira_settings import JiraConnectionType

    settings = JiraConnectionSettings()
    if settings.connection_type is JiraConnectionType.CLOUD:
        from jira_telegram_bot.adapters.repositories.jira.jira_cloud_repository import (
            JiraCloudRepository,
        )

        jira = JiraCloudRepository(settings).jira
        raw = jira.search_users(query=".", maxResults=False)
    else:
        from jira_telegram_bot.adapters.repositories.jira.jira_server_repository import (
            JiraServerRepository,
        )

        jira = JiraServerRepository(settings).jira
        raw = jira.search_users(".", maxResults=False, includeInactive=False)

    return [
        {
            "name": getattr(user, "name", None) or getattr(user, "accountId", ""),
            "display_name": getattr(user, "displayName", ""),
            "email": getattr(user, "emailAddress", None),
            "active": getattr(user, "active", True),
        }
        for user in raw
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="Path to user_config.json")
    parser.add_argument("--apply", action="store_true", help="Write the additions")
    parser.add_argument("--exclude", nargs="*", default=[], help="More usernames to skip")
    args = parser.parse_args()

    path = Path(args.config)
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    existing = [entry.get("jira_username", "") for entry in config.values()]

    missing = find_missing(fetch_jira_users(), existing, args.exclude)
    if not missing:
        print("Nothing missing: every active Jira user is in user_config.")
        return 0

    print(f"{len(missing)} Jira user(s) missing from {path}:")
    for user in missing:
        print(f"  {user['name']:<24} {user['display_name']:<28} {user.get('email') or '-'}")

    if not args.apply:
        print("\nDry run. Re-run with --apply to add them (a backup is written first).")
        return 0

    if path.exists():
        backup = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(path, backup)
        print(f"\nBackup: {backup}")
    path.write_text(
        json.dumps(add_users(config, missing), indent=4, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Added {len(missing)} user(s). Fill in telegram_username and "
          "telegram_user_chat_id for each so the bot can reach them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
