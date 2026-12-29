"""Tests for messages about Dependabot pull requests."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest

from hub_bot import dependency_updates as updates

MONDAY_9 = datetime(2027, 1, 4, 9)
MONDAY_10 = datetime(2027, 1, 4, 10)
PATCHED = {"security_vulnerability": {"first_patched_version": {"identifier": "2.0"}}}
UNPATCHED = {"security_vulnerability": {"first_patched_version": None}}


def pull(number: int) -> dict[str, Any]:
    return {
        "number": number,
        "title": "Bump the group",
        "html_url": f"https://github.com/katrinio/finpipe/pull/{number}",
        "repository_url": "https://api.github.com/repos/katrinio/finpipe",
    }


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Pull request 1 is a security update, the others are regular."""
    answers: dict[str, Any] = {"items": [pull(1), pull(2)], "alerts": [PATCHED]}

    async def get(_session: object, path: str, **_params: str) -> Any:
        if "error" in answers:
            raise aiohttp.ClientResponseError(MagicMock(), (), status=answers["error"])
        if path == "/search/issues":
            return {"items": answers["items"]}
        if path.endswith("/actions/runs"):
            return {"workflow_runs": [{"status": "completed", "conclusion": "success"}]}
        if path.endswith("/dependabot/alerts"):
            return answers["alerts"]
        group = "security" if path.endswith("/1") else "minor-and-patch"
        return {"head": {"sha": "abc", "ref": f"dependabot/pip/{group}-0a1b2c"}}

    monkeypatch.setattr(updates, "_get", get)
    return answers


@pytest.fixture
def state(tmp_path: Path) -> Path:
    """The digest of the week before MONDAY_10 is already sent."""
    path = tmp_path / "state.json"
    path.write_text('{"digest": "2026-53"}')
    return path


def sent(bot: AsyncMock) -> list[str]:
    return [call.args[1] for call in bot.send_message.await_args_list]


async def test_urgent_update_is_sent_at_once_and_only_once(github: dict[str, Any], state: Path) -> None:
    bot = AsyncMock()
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)

    (text,) = sent(bot)
    assert text.startswith("🚨")
    assert "finpipe: Bump the group\n✅ тесты прошли\nhttps://github.com/katrinio/finpipe/pull/1" in text
    assert "/pull/2" not in text


@pytest.mark.parametrize("alerts", [[], [UNPATCHED]])
async def test_update_without_fixable_high_alert_waits_for_digest(
    github: dict[str, Any], state: Path, alerts: list[dict[str, Any]]
) -> None:
    bot = AsyncMock()
    github["alerts"] = alerts
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    assert sent(bot) == []
    github["alerts"] = [PATCHED]
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    assert sent(bot)[0].startswith("🚨")


async def test_digest_lists_everything_once_a_week(github: dict[str, Any], state: Path) -> None:
    bot = AsyncMock()
    github["alerts"] = []
    for now in (MONDAY_9, MONDAY_10, MONDAY_10 + timedelta(days=3), MONDAY_10 + timedelta(days=7)):
        await updates.check_dependency_updates(MagicMock(), bot, 7, now, state)
    assert len(sent(bot)) == 2
    assert all(text.startswith("📦") and "/pull/1" in text and "/pull/2" in text for text in sent(bot))


async def test_no_pull_requests_no_messages(github: dict[str, Any], tmp_path: Path) -> None:
    bot = AsyncMock()
    github["items"] = []
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_10, tmp_path / "data" / "new.json")
    assert sent(bot) == []


async def test_failed_send_is_retried(github: dict[str, Any], state: Path) -> None:
    bot = AsyncMock()
    bot.send_message.side_effect = [RuntimeError, None]
    with pytest.raises(RuntimeError):
        await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    assert len(sent(bot)) == 2


@pytest.mark.parametrize("status", [401, 403])
async def test_rejected_token_is_reported_once_and_keeps_history(
    github: dict[str, Any], state: Path, status: int
) -> None:
    bot = AsyncMock()
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    github["error"] = status
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    del github["error"]
    await updates.check_dependency_updates(MagicMock(), bot, 7, MONDAY_9, state)
    assert sent(bot)[1:] == [updates.TOKEN_REJECTED]


@pytest.mark.parametrize(
    ("runs", "mark"),
    [
        ([], "▫️"),
        ([("completed", "success"), ("in_progress", None)], "⏳"),
        ([("completed", "failure"), ("in_progress", None)], "❌"),
        ([("completed", "success"), ("completed", "skipped")], "✅"),
    ],
)
def test_status(runs: list[tuple[str, str | None]], mark: str) -> None:
    assert updates._status([{"status": s, "conclusion": c} for s, c in runs]).startswith(mark)


def test_long_list_is_split() -> None:
    messages = updates._messages("title", ["x" * 1500] * 5)
    assert len(messages) > 1
    assert all(len(message) <= updates.MESSAGE_LIMIT for message in messages)
    assert "".join(messages).count("x") == 7500


async def test_without_token_nothing_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_PR_TOKEN", raising=False)
    await updates.watch_dependency_updates(AsyncMock())
