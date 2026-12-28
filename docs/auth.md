# Authentication and Navigation

The Hub Bot is a navigation menu for the applications it lists. It does not
authenticate users for Postbox and does not create or sign login tokens.

## Postbox

The Postbox button opens `https://postbox.finpipe.net/`. Postbox handles sign-in directly
through Google or Telegram Login and applies its own registration and invitation
rules. The Hub Bot does not receive or store Postbox credentials or sessions.

## Configuration

The Hub Bot needs only its own Telegram bot token. Project links and descriptions
live in `src/hub_bot/applications/registry.py`: each project is one entry there and
one row of `[link] [О проекте]` buttons in the bot.

Google and Telegram Login client credentials belong to the Postbox deployment,
not to the Hub Bot.
