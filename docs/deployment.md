# Deployment Guide — The Hub Bot Production

## Architecture Overview

```
Telegram API
      ↑ (HTTPS outbound)
      ↓
┌──────────────────────────┐
│   The Hub Bot Container  │
│  (Python 3.14 + aiogram) │
│   Polling-based          │
│   No HTTP server         │
└──────────────────────────┘
      ↑
      ↓
┌──────────────────────────┐
│   Docker Compose         │
│   (compose.yml)          │
└──────────────────────────┘
      ↑
      ↓
┌──────────────────────────┐
│   VPS                    │
│   (Linux, Docker daemon) │
└──────────────────────────┘
```

**Key properties:**
- ✓ Single polling instance (one bot token, one process)
- ✓ No HTTP server, no public port
- ✓ Restart policy: `unless-stopped`
- ✓ Graceful shutdown via SIGTERM
- ✓ Logs to stdout/stderr (Docker captures them)
- ✓ Configuration via environment variables

---

## Prerequisites

On the target VPS:

1. **Docker and Docker Compose** installed
   ```bash
   docker --version       # ≥ 20.10
   docker compose version # ≥ 2.x
   ```

2. **Production secrets:**
   - `TELEGRAM_BOT_TOKEN` (from @BotFather)

3. **Access to repository** (git clone)

---

## Required Environment Variables

### TELEGRAM_BOT_TOKEN

Telegram bot token from @BotFather.

```
Format: <numeric>:<alphanumeric>
Example: 123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11
```

**Do NOT share or commit this token.**

### ADMIN_TELEGRAM_ID

(Optional) Telegram user ID for receiving user feedback from beta-tested applications.

```bash
# Get your ID:
# 1. Send any message to @userinfobot in Telegram
# 2. It will reply with your user ID
# 3. Copy that number here

Example: 123456789
```

**If not set:** Feedback feature remains accessible but users see an error when submitting.

**Do NOT use:** Group chat IDs or channel IDs. This must be a personal user ID.

---

## Directory Structure

Production layout on VPS:

```
/home/username/projects/hub-bot/
├── compose.yml          # Docker Compose configuration
├── .env                 # Production secrets (mode 600)
├── data/                # SQLite database and watcher state
├── Dockerfile           # Build configuration
├── .dockerignore        # Build exclusions
├── src/                 # Application source
├── pyproject.toml       # Dependencies
├── poetry.lock          # Locked versions
└── docs/                # Documentation
```

**On your machine (before deploy):**

```bash
git clone https://github.com/katrintt/the-hub-bot.git
cd the-hub-bot
```

---

## First Deployment

⚠️ **BEFORE YOU START:** Stop any local bot instances with the same token:

```bash
pkill -f "python -m hub_bot"     # Kill local bot if running
sleep 2                          # Wait for cleanup
ps aux | grep "python -m hub_bot"  # Verify it's stopped (should be empty)
```

**Why?** Only ONE polling instance can use the token. Running both local and production simultaneously will cause conflicts.

---

### 1. Prepare Environment File

```bash
# Copy template
cp .env.example .env

# Restrict permissions (production secrets)
chmod 600 .env

# Edit with production values
nano .env
```

Fill in:
```
TELEGRAM_BOT_TOKEN=<your-bot-token>
ADMIN_TELEGRAM_ID=<your-user-id>  # Admin notifications, feedback, and statistics
```

### 2. Build Docker Image

```bash
# Build locally or pull from registry
APP_VERSION=$(git describe --tags --always) docker compose build  # the version in the logs

# Verify build
docker images | grep the-hub-bot
```

### 3. Start Container

```bash
# Start in background (detached)
docker compose up -d

# Check status
docker compose ps
```

Expected output:
```
NAME            STATUS          PORTS
the-hub-bot     Up 2 seconds    
```

### 4. Verify Startup

```bash
# View last 100 lines of logs
docker compose logs --tail=100 hub-bot

# Expected log output:
# {"timestamp": "…", "level": "INFO", …, "component": "hub_bot", "message": "Starting polling"}
```

If you see configuration errors:
```
{"timestamp": "…", "level": "CRITICAL", …, "message": "Wrong configuration", "error": "TELEGRAM_BOT_TOKEN not found…"}
```

Then check `.env` values and permissions without printing secrets:
```bash
test -s .env && ls -l .env
docker compose restart hub-bot
docker compose logs --tail=100 hub-bot
```

### 5. Run Smoke Test

See [Smoke Test](#smoke-test) section below.

---

## Update Flow

Production deploy is automated by GitHub Actions. A push or merge to `main` starts `.github/workflows/release.yml`.
The workflow first runs:

```bash
poetry run pytest
poetry run ruff check .
poetry run mypy src
```

Only after those checks pass, it makes a release for `feat`, `fix` and `chore(deps)` commits. A new release starts
`.github/workflows/deploy.yml`: GitHub Actions connects to the VPS over SSH and runs the production deploy script.
Pull requests are not deployed before merge.

A manual deploy or rollback goes through **GitHub Actions → 🚀 Deploy → Run workflow** with a release tag or a commit SHA.

### Remote Deploy Script

The workflow executes this on the VPS:

```bash
set -euo pipefail

cd ~/projects/hub-bot

git fetch --tags origin
git checkout --force --detach "$REF"  # the release tag

test -s .env
mkdir -p data/watcher

APP_VERSION=$(git describe --tags --always) docker compose build  # the version in the logs
install -m 600 /dev/null ~/hub-bot-alembic.log  # only the owner may read it, also if the file was there already
docker compose run --rm hub-bot alembic upgrade head >> ~/hub-bot-alembic.log 2>&1
docker compose up -d --remove-orphans

sleep 5
docker compose ps
# stops with an error if the container is missing, not running or restarting
docker compose exec -T hub-bot alembic current 2>> ~/hub-bot-alembic.log
docker image prune -f
```

The log of the workflow is public, so it never shows the log of the container or of the migration. After a failed deploy
it shows the state, the exit code and the number of restarts, and names the command to run on the server:
`docker logs --tail=100 the-hub-bot` or `cat ~/hub-bot-alembic.log`.

The deploy intentionally does not run `docker compose down`, does not run `git clean`, does not scale the service, and does not start another bot instance in CI.
Compose only reads `.env` and does not mount it into the container. Watcher state is stored under
`data/watcher`, which is gitignored and bind-mounted into `/app/data`; normal deploys do not overwrite it.
GitHub Actions passes only SSH connection secrets and never passes or prints application secrets such as `TELEGRAM_BOT_TOKEN`.

The workflow uses:

```yaml
concurrency:
  group: production-deploy
  cancel-in-progress: true
```

This prevents overlapping production deploy jobs for the polling bot.

### Rollback

If the new version has issues:

```bash
cd ~/projects/hub-bot

git log --oneline
git reset --hard <known-good-commit>
APP_VERSION=$(git describe --tags --always) docker compose build  # the version in the logs
docker compose up -d

docker compose ps
docker compose logs --tail=100 hub-bot
```

The next release will replace the rolled back version. To make rollback durable, revert or fix `main` and let the workflow release that commit.

---

## Operational Tasks

### View Logs

Run these on the VPS from `~/projects/hub-bot`.

**Live logs (follow mode):**
```bash
docker compose logs -f hub-bot
```

**Last N lines:**
```bash
docker compose logs --tail=100 hub-bot
```

**Timestamps enabled:**
```bash
docker compose logs --timestamps hub-bot
```

### Restart Container

Useful after configuration changes or to recover from transient issues:

```bash
# Restart (maintains data/logs)
docker compose restart hub-bot

# Forceful restart
docker compose kill hub-bot
docker compose up -d
```

### Stop Container

For maintenance:

```bash
# Graceful stop (SIGTERM, allows clean shutdown)
docker compose stop hub-bot

# Verify stopped
docker compose ps

# Restart
docker compose start hub-bot
```

### Check Resource Usage

```bash
docker stats the-hub-bot
```

Shows: CPU %, memory usage, network I/O, block I/O.

### Inspect Container

```bash
# Running processes
docker compose exec hub-bot ps aux

# Current working directory
docker compose exec hub-bot pwd
```

---

## Logs and Monitoring

### Log Output

All logs from the container are captured by Docker and can be viewed:

```bash
docker compose logs hub-bot
```

**Format:** one JSON object per line, by the
[standard of Hub Kit](https://github.com/katrinio/hub-kit/blob/v1.5.0/docs/logging.md):

```json
{"timestamp": "2026-12-31T14:35:12.345Z", "level": "INFO", "service": "hub-bot", "version": "v1.18.0", "component": "hub_bot.telegram.handlers.broadcast", "message": "Broadcast not delivered", "request_id": "tg-101", "error": "SendMessage: bot was blocked by the user", "kind": "TelegramForbiddenError"}
```

- `request_id` is the ID of the update in Telegram, `tg-<update_id>`. All records about one update have it, also those of
  aiogram and of background tasks
- `where` is the last line of our code in the stack of an error. The middle of a long `stack` is cut
- `version` is the tag or commit of the deploy
- `LOG_LEVEL` in `.env` changes the level, `INFO` by default
- The lines of the start command are plain text, `fromjson?` skips them

```bash
docker logs the-hub-bot 2>&1 | jq -cR 'fromjson? | select(.level == "ERROR" or .level == "CRITICAL")'
docker logs the-hub-bot 2>&1 | jq -cR 'fromjson? | select(.request_id == "tg-101")'
docker logs the-hub-bot 2>&1 | jq -rR 'fromjson? | select(.stack) | .where, .stack'
```

Alembic writes the same format to stderr, because its stdout is the result of the command.

### Important: Secrets NOT Logged

Verified in code:
- ✓ `TELEGRAM_BOT_TOKEN` — never logged
- ✓ JWT tokens — never logged
- ✓ Full Postbox auth URLs — never logged (only error types)
- ✓ `DATABASE_URL` — never logged, an error about it does not quote it
- ✓ Errors — `error_text` in `hub_bot/logs.py` shows only codes and known phrases, such as `SQLITE_BUSY` or an HTTP
  status, never the text of an error, SQL or the names of columns. `<message hidden>` stands for everything else
- ✓ Updates — aiogram writes them at `DEBUG`, so its level is never below `INFO`

What this does not cover:
- text passed to the logger ready-made, such as `f"{error}"`, and the `repr` of objects of aiogram
- values written in the source code: a stack trace shows its lines. So no real data in migrations
- what Python prints itself: an error in `__del__` or before the logs are set up
- the watcher, which is a separate program

Example safe logging:
```python
# ✓ GOOD: a constant message, the error itself
logger.error("Failed to save feedback", exc_info=True)
logger.info("Broadcast not delivered", extra={"error": error})

# ✗ BAD (not in code): ready text with everything the error quotes
# logger.error(f"Failed: {error}")
```

### Log Rotation

Docker json-file driver is configured with log rotation:
- **Max file size:** 10 MB
- **Max files:** 3 (30 MB total per container)

Located at:
```
/var/lib/docker/containers/<container-id>/<container-id>-json.log
```

No manual rotation needed.

---

## Graceful Shutdown

The bot correctly handles shutdown signals:

```bash
# SIGTERM from 'docker compose stop'
docker compose stop hub-bot

# OR from 'docker compose down'
docker compose down
```

**What happens:**

1. Docker sends SIGTERM to bot process
2. aiogram gracefully stops polling
3. Bot closes Telegram session
4. Logs: `"Bot session closed"`
5. Process exits (exit code 0)

**Timeout:** Docker waits 10 seconds for graceful shutdown, then kills.

You can verify this behavior:
```bash
docker compose stop --time=20 hub-bot  # Custom timeout
```

---

## Restart Behavior

### Automatic Restart (after crash)

Configured in `compose.yml`:
```yaml
restart: unless-stopped
```

**What it does:**
- Bot crashes? Automatically restarts
- Bot runs successfully? Continues running
- VPS reboots? Bot starts automatically
- Manual `docker compose stop`? Container stops (respects unless-stopped)

### Testing Restart

```bash
# Force container exit (simulates crash)
docker compose exec hub-bot kill 1

# Check logs (should show restart)
docker compose logs --tail=20 hub-bot

# Verify it's running again
docker compose ps
```

---

## Health Strategy

### Current Approach: Process + Restart Policy

This Hub Bot deployment uses a minimal health strategy:

1. **Process alive check:** Docker restarts if main process dies
2. **Restart policy:** Automatic recovery from crashes
3. **Manual monitoring:** Administrator checks logs periodically

**Why not a dedicated healthcheck?**
- No HTTP server to check (polling bot)
- Adding FastAPI just for health would add complexity
- Simple `docker stats` is sufficient for this service

### Simple Monitoring (Manual)

```bash
# Is container running?
docker compose ps

# Recent logs (check for errors)
docker compose logs --tail=50 hub-bot | grep -i error

# Resource usage
docker stats the-hub-bot
```

For production, recommend:
- Set up log aggregation (e.g., Loki) for metrics
- Configure alerts on error patterns
- Daily manual checks of logs

---

## ⚠️ CRITICAL REQUIREMENT: Single Polling Instance

🚨 **MUST READ BEFORE FIRST DEPLOY** 🚨

Only ONE polling instance must be active with a given Telegram bot token at any time.

### Why?

Telegram only allows one polling connection per bot. If multiple instances poll:
- Both receive updates (duplicate processing)
- Conflicts arise in shared state
- Bot behavior becomes unpredictable

### How to ensure it?

1. **Never scale the service:**
   ```yaml
   # ✓ CORRECT (compose.yml):
   services:
     hub-bot:
       # No replicas, no scaling
   ```

   ```bash
   # ✗ WRONG (would break polling):
   docker compose up -d --scale hub-bot=3
   ```

2. **STOP the local bot before starting production:**
   ```bash
   # ✗ CRITICAL ERROR: Both polling with same token
   poetry run python -m hub_bot &
   docker compose up -d  # BREAKS — both will fight for updates
   
   # ✓ CORRECT: Only one instance
   pkill -f "python -m hub_bot"     # Kill local bot
   sleep 2
   docker compose up -d             # Start production
   ```
   
   **Warning:** If you leave local bot running during production smoke test:
   - Both instances receive updates (duplicates)
   - Messages may be handled by wrong instance
   - Bot appears "broken" or unreliable
   - Telegram API sees polling conflicts

3. **Verify single instance:**
   ```bash
   docker compose ps | grep hub-bot  # Should show 1 container
   docker stats the-hub-bot           # Should show 1 process
   ```

---

## Postbox Navigation

The Hub Bot only links to Postbox (`https://postbox.finpipe.net/`); the URL lives in
`src/hub_bot/applications/registry.py`. Sign-in through Google or Telegram, registration limits, and invitations are managed by Postbox.
The Hub Bot does not need Postbox OAuth credentials or a shared signing secret.

---

## Smoke Test

After deployment, run this checklist to verify everything works:

### Prerequisites

- Hub Bot container is running (`docker compose ps`)
- You have a valid Telegram account
- You can access deployed Postbox

### Test Steps

1. **Container running**
   ```bash
   docker compose ps
   # STATUS: Up X seconds
   ```

2. **No startup errors**
   ```bash
   docker compose logs hub-bot | grep -i error
   # Should show: (no errors, only info/debug)
   ```

3. **Open Telegram, send /start**
   - Expected: "The Hub" with "Доступные проекты" and "📣 Последняя новость" buttons

4. **Click "Доступные проекты"**
   - Expected: a list saying Postbox is open and Roll is by invitation
   - One row per project: "📦 Postbox" / "🎞️ Roll 🔒" and "О проекте"
   - Last row: "← The Hub"

5. **Click "О проекте"**
   - Expected: a short description, "Открыть Postbox ↗", "💬 Обратная связь", "← Проекты"

6. **Click "📦 Postbox"**
   - Browser opens https://postbox.finpipe.net/
   - Sign-in is completed directly in Postbox with Google or Telegram

7. **Go back to Telegram, send /start again**
   - Menu appears again

8. **Test restart**
   ```bash
   docker compose restart hub-bot
   
   # Wait 2 seconds for startup
   sleep 2
   
   # Send /start in Telegram
   # Should work same as step 3
   ```

**If any step fails:**

```bash
# Check logs for errors
docker compose logs --tail=100 hub-bot

# Common issues:
# - "TELEGRAM_BOT_TOKEN not found" → check .env
# - No response from bot → check Docker status, network connectivity
```

---

## Security Checklist

Before production:

- [x] Container runs as non-root user (`appuser`)
- [x] `.env` not committed to git (add to `.gitignore`)
- [x] `.env` permissions: `600` (readable only by owner)
- [x] Secrets NOT in Dockerfile build args
- [x] Secrets NOT in image layers (docker image inspect)
- [x] Secrets NOT logged by application
- [x] No published ports in `compose.yml`
- [x] `.dockerignore` excludes `.git`, `.env`, secrets
- [x] Only one polling instance active
- [x] Logs are captured by Docker driver

---

## Configuration References

### Environment Variables

```bash
# Required
TELEGRAM_BOT_TOKEN=<bot-token>
```

### Files

- `compose.yml` — Docker Compose configuration
- `.env` — Production secrets (not committed)
- `Dockerfile` — Container build definition
- `pyproject.toml` — Python dependencies
- `poetry.lock` — Locked versions

### Useful Commands

```bash
# Deployment
APP_VERSION=$(git describe --tags --always) docker compose build  # the version in the logs
docker compose up -d
docker compose down

# Operations
docker compose logs -f hub-bot
docker compose restart hub-bot
docker compose ps
docker stats the-hub-bot

# Debugging
docker compose exec hub-bot env | cut -d= -f1  # names only, the values are secrets
docker compose exec hub-bot ps aux
```

---

## Troubleshooting

### Bot doesn't start / exits immediately

```bash
docker compose logs hub-bot
```

**Common causes:**

1. **Missing TELEGRAM_BOT_TOKEN**
   ```
   {"timestamp": "…", "level": "CRITICAL", …, "message": "Wrong configuration", "error": "TELEGRAM_BOT_TOKEN not found…"}
   ```
   Fix: Set in `.env`, restart

2. **Network issues** (can't reach Telegram API)
   ```
   ERROR - requests.ConnectionError: HTTPConnectionPool
   ```
   Fix: Check VPS internet, proxy settings

3. **Invalid token format**
   ```
   ERROR - ...InvalidBotTokenException
   ```
   Fix: Verify token from @BotFather, no extra spaces

### Bot starts but doesn't respond to /start

```bash
# Check logs
docker compose logs hub-bot | grep -i start

# Verify handlers are loaded
docker compose logs hub-bot | grep -i "handler\|router"

# Restart
docker compose restart hub-bot
```

### Postbox link does not open

```bash
# Verify it's reachable from VPS
docker compose exec hub-bot curl -I https://postbox.finpipe.net
```

### High memory or CPU usage

```bash
docker stats the-hub-bot

# Check for polling loops or event leaks
docker compose logs --tail=200 hub-bot | tail -50
```

If excessive, check for bot crash/restart loop:
```bash
docker compose logs hub-bot | grep -i restart
```

---

## Next Steps

### Monitoring & Observability

For production, consider:
- Log aggregation (Loki, ELK)
- Metrics collection (Prometheus)
- Alerting (Grafana, PagerDuty)
- But keep this stage minimal; add as needed

### Automated Deployments

GitHub Actions automatically deploys every new release from `main`.
Manual deploy is available from **GitHub Actions → 🚀 Deploy → Run workflow**.
The diagnostic `SSH Check` workflow remains manual and does not deploy code.

---

## Support & Documentation

For issues:

1. Check logs: `docker compose logs hub-bot`
2. Review this guide's Troubleshooting section
3. Check application documentation: `docs/auth.md`, `docs/architecture.md`
4. Review code: `src/hub_bot/__main__.py` (startup), `src/hub_bot/handlers.py` (auth)

---

**Last updated:** 2026-07-28
**Version:** 1.1 (Automated GitHub Actions production deployment)
