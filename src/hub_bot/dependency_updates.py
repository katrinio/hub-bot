"""Tell the administrator about Dependabot pull requests."""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp
from aiogram import Bot

from hub_bot.config import get_admin_telegram_id, get_app_timezone, get_github_token

logger = logging.getLogger(__name__)

API = "https://api.github.com"
QUERY = "is:pr is:open archived:false author:app/dependabot user:katrinio"
STATE_PATH = Path("data/dependency-updates.json")
INTERVAL_SECONDS = 3600
DIGEST_HOUR = 10
MESSAGE_LIMIT = 4000
TOKEN_REJECTED = (
    "⚠️ GitHub не принимает токен GITHUB_PR_TOKEN, или ему не хватает прав. "
    "Обновите его в Infisical и перезапустите бота."
)


@dataclass
class PullRequest:
    url: str
    text: str
    urgent: bool


async def watch_dependency_updates(bot: Bot) -> None:
    """Check every hour while the bot runs."""
    token, admin_id = get_github_token(), get_admin_telegram_id()
    if not token or admin_id is None:
        logger.info("Dependency updates are off: GITHUB_PR_TOKEN or ADMIN_TELEGRAM_ID is not set")
        return
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as session:
        while True:
            try:
                await check_dependency_updates(session, bot, admin_id, datetime.now(ZoneInfo(get_app_timezone())))
            except Exception:
                logger.exception("Dependency update check failed")
            await asyncio.sleep(INTERVAL_SECONDS)


async def check_dependency_updates(
    session: aiohttp.ClientSession, bot: Bot, admin_id: int, now: datetime, state_path: Path = STATE_PATH
) -> None:
    """Send urgent security updates at once and list all open pull requests once a week."""
    state: dict[str, Any] = {"urgent": [], "digest": "", "token_rejected": False}
    if state_path.exists():
        state |= json.loads(state_path.read_text())
    try:
        found = await _get(session, "/search/issues", q=QUERY, per_page="100")
        pulls = [await _describe(session, item) for item in found["items"]]
    except aiohttp.ClientResponseError as error:
        if error.status not in {401, 403}:
            raise
        if not state["token_rejected"]:
            await bot.send_message(admin_id, TOKEN_REJECTED)
            _save(state_path, {**state, "token_rejected": True})
        return
    state["token_rejected"] = False

    new = [pull for pull in pulls if pull.urgent and pull.url not in state["urgent"]]
    await _send(bot, admin_id, "🚨 Важные исправления безопасности", new)
    # Only open pull requests are kept, so the file does not grow.
    state["urgent"] = [pull.url for pull in pulls if pull.urgent]
    _save(state_path, state)

    # The week starts on Monday at DIGEST_HOUR; a bot that was down then sends the list later.
    week = "{}-{}".format(*(now - timedelta(hours=DIGEST_HOUR)).isocalendar())
    if state["digest"] != week:
        await _send(bot, admin_id, "📦 Обновления зависимостей за неделю", pulls)
        _save(state_path, {**state, "digest": week})


async def _describe(session: aiohttp.ClientSession, item: dict[str, Any]) -> PullRequest:
    repo = item["repository_url"].removeprefix(f"{API}/repos/")
    head = (await _get(session, f"/repos/{repo}/pulls/{item['number']}"))["head"]
    runs = await _get(session, f"/repos/{repo}/actions/runs", head_sha=head["sha"])
    urgent = False
    # The branch carries the group name from dependabot.yml.
    if "/security-" in head["ref"]:
        alerts = await _get(session, f"/repos/{repo}/dependabot/alerts", state="open", severity="high,critical")
        urgent = any(alert["security_vulnerability"]["first_patched_version"] for alert in alerts)
    text = f"{repo.split('/')[1]}: {item['title']}\n{_status(runs['workflow_runs'])}\n{item['html_url']}"
    return PullRequest(url=item["html_url"], text=text, urgent=urgent)


async def _send(bot: Bot, admin_id: int, title: str, pulls: list[PullRequest]) -> None:
    for text in _messages(title, [pull.text for pull in pulls]):
        await bot.send_message(admin_id, text, disable_web_page_preview=True)


def _status(runs: list[dict[str, Any]]) -> str:
    if not runs:
        return "▫️ тестов нет"
    if any(run["status"] == "completed" and run["conclusion"] not in {"success", "skipped", "neutral"} for run in runs):
        return "❌ тесты не прошли"
    if any(run["status"] != "completed" for run in runs):
        return "⏳ тесты идут"
    return "✅ тесты прошли"


def _messages(title: str, entries: list[str]) -> list[str]:
    """Join entries into as few messages as Telegram's length limit allows."""
    messages: list[str] = []
    for entry in entries:
        if messages and len(messages[-1]) + len(entry) + 2 <= MESSAGE_LIMIT:
            messages[-1] += f"\n\n{entry}"
        else:
            messages.append(entry if messages else f"{title}\n\n{entry}")
    return messages


async def _get(session: aiohttp.ClientSession, path: str, **params: str) -> Any:
    async with session.get(f"{API}{path}", params=params) as response:
        response.raise_for_status()
        return await response.json()


def _save(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state))
    temporary.replace(path)
