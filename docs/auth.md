# Authentication and Navigation

The Hub Bot is a navigation menu for the applications it lists. It does not
authenticate users for Postbox and does not create or sign login tokens.

## Postbox

The Postbox button opens `POSTBOX_URL/login`. Postbox handles sign-in directly
through Google or Telegram Login and applies its own registration and invitation
rules. The Hub Bot does not receive or store Postbox credentials or sessions.

## Configuration

The Hub Bot needs its own Telegram bot token and the public Postbox URL:

```dotenv
TELEGRAM_BOT_TOKEN=...
POSTBOX_URL=https://postbox.finpipe.net
```

Google and Telegram Login client credentials belong to the Postbox deployment,
not to the Hub Bot.
