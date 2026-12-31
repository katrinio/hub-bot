"""Runs the script of the deploy workflow with stand-ins for the tools of the server. Its log is public."""

import os
import re
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SECRET = "SynthPassw0rd"

DOCKER = f"""#!/bin/bash
echo "$*" >> "$HOME/calls"
case "$*" in *build*) echo "version=$APP_VERSION" >> "$HOME/calls" ;; esac
case "$*" in
  *"alembic upgrade head"*) echo "{SECRET} in the migration" >&2; [ "$CASE" != migration ] ;;
  *"alembic current"*) echo "{SECRET} in stderr" >&2; echo "c4d8f2a6b1e3 (head)"; [ "$CASE" != silent ] ;;
  *logs*) echo "{SECRET} in the log of the container" ;;
  *"ps -q"*) [ "$CASE" = missing ] || echo synthetic-id ;;
  *"{{{{.State.Status}}}} restarting"* | *"status="*)
    echo "status=restarting restarting=true exit_code=1 oom_killed=false restarts=4" ;;
  *"{{{{.State.Status}}}}"*) [ "$CASE" = restarting ] && echo restarting || echo running ;;
  *"{{{{.State.Restarting}}}}"*) [ "$CASE" = restarting ] && echo true || echo false ;;
esac
"""
INFISICAL = """#!/bin/bash
[ "$1" = login ] && { echo token; exit; }
while [ "$1" != -- ]; do shift; done
shift
exec "$@"
"""


def _script() -> str:
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text()
    return textwrap.dedent(workflow.split("          script: |\n", 1)[1])


def _deploy(home: Path, case: str) -> subprocess.CompletedProcess[str]:
    tools = home / "bin"
    tools.mkdir()
    nothing = "#!/bin/bash\n"
    for name, text in {
        "docker": DOCKER,
        "infisical": INFISICAL,
        "git": nothing,
        "sleep": nothing,
        "crontab": "#!/bin/bash\nexit 1\n",
    }.items():
        (tools / name).write_text(text)
        (tools / name).chmod(0o755)
    (home / "projects" / "hub-bot").mkdir(parents=True)
    (home / "projects" / "hub-bot" / ".env").write_text("APP_TIMEZONE=UTC\n")
    (home / ".config" / "infisical").mkdir(parents=True)
    (home / ".config" / "infisical" / "hub-bot-auth.env").write_text(
        "INFISICAL_CLIENT_ID=a\nINFISICAL_CLIENT_SECRET=b\nINFISICAL_PROJECT_ID=c\n"
    )
    environment = {"PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(home), "REF": "v1.0.0", "CASE": case}
    return subprocess.run(
        ["bash", "-c", _script()], env=environment, capture_output=True, text=True, check=False, cwd=home
    )


def test_successful_deploy_shows_the_revision_and_no_logs(tmp_path: Path) -> None:
    result = _deploy(tmp_path, "ok")
    assert result.returncode == 0, result.stderr
    assert "c4d8f2a6b1e3 (head)" in result.stdout
    assert SECRET not in result.stdout + result.stderr
    assert " logs" not in (tmp_path / "calls").read_text()
    assert "version=v1.0.0" in (tmp_path / "calls").read_text()  # for the logs


@pytest.mark.parametrize(
    ("case", "error", "where"),
    [
        ("migration", "migration failed, the earlier container was not touched", "hub-bot-alembic.log"),
        ("missing", "hub-bot container is missing after deploy", "docker ps -a"),
        ("restarting", "hub-bot container is not healthy after deploy", "docker logs --tail=100 the-hub-bot"),
        ("silent", "hub-bot container does not answer", "docker logs --tail=100 the-hub-bot"),
    ],
)
def test_failed_deploy_says_what_happened_and_where_to_look(case: str, error: str, where: str, tmp_path: Path) -> None:
    result = _deploy(tmp_path, case)
    assert result.returncode == 1
    assert f"ERROR: {error}" in result.stdout
    assert "exit_code=1 oom_killed=false restarts=4" in result.stdout
    assert where in result.stdout
    assert SECRET not in result.stdout + result.stderr


@pytest.mark.parametrize("earlier_rights", [None, 0o644, 0o666, 0o400])
def test_failed_migration_keeps_its_details_private_on_the_server(earlier_rights: int | None, tmp_path: Path) -> None:
    log = tmp_path / "hub-bot-alembic.log"
    if earlier_rights is not None:
        log.write_text("from an earlier deploy")
        log.chmod(earlier_rights)
    _deploy(tmp_path, "migration")
    assert SECRET in log.read_text()
    assert "earlier deploy" not in log.read_text()
    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    assert " up -d" not in (tmp_path / "calls").read_text()


def test_manual_commands_make_the_log_private_first(tmp_path: Path) -> None:
    guide = (ROOT / "docs" / "deployment.md").read_text()
    lines = [line for line in re.findall(r"```bash\n(.*?)```", guide, re.DOTALL) if "hub-bot-alembic.log" in line]
    assert len(lines) == 1
    first, *others = [line for line in lines[0].splitlines() if "hub-bot-alembic.log" in line]
    log = tmp_path / "hub-bot-alembic.log"
    log.write_text("from an earlier deploy")
    log.chmod(0o644)

    subprocess.run(["bash", "-c", first], env={"PATH": os.environ["PATH"], "HOME": str(tmp_path)}, check=True)

    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    assert others
    assert all(">> ~/hub-bot-alembic.log" in line for line in others)
