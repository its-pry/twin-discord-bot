# Twin

**Replies in your voice.**

A Discord bot that imitates your writing style using your exported messages and DeepSeek AI.

**Version:** 1.1.0 · **Repo:** [its-pry/twin-discord-bot](https://github.com/its-pry/twin-discord-bot)

## Features

- Style imitation from your `Messages/` archive
- GIF replies based on your most-used GIFs
- 1-3 sentence replies, split across multiple Discord messages
- Per-user conversation memory
- Setup wizard, health checks, and status command
- Owner commands and rate limiting

## Requirements

- Python 3.10+
- Discord bot token ([Discord Developer Portal](https://discord.com/developers/applications))
- DeepSeek API key (or OpenAI API key as well)
- Exported Discord messages (your messages only)

## Quick start

```bash
git clone https://github.com/its-pry/twin-discord-bot.git
cd twin-discord-bot
chmod +x start.sh
./start.sh
```

Or manually:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
cp user_settings.example.json user_settings.json
python bot.py setup
python bot.py run
```

## Environment variables (`.env`)

```env
DISCORD_TOKEN=your_discord_bot_token
DEEPSEEK_API_KEY=your_deepseek_api_key
OWNER_ID=your_discord_user_id
COOLDOWN_SECONDS=3
DM_ONLY=0
```

`OWNER_ID` enables owner-only `!reload`. Enable Developer Mode in Discord, then right-click your profile and copy your user ID.

## Messages export format

Place your export in `Messages/`:

```
Messages/
  index.json
  c<channel_id>/
    messages.json
    channel.json
```

Each message in `messages.json`:

```json
{
  "ID": 123,
  "Timestamp": "2026-01-01 12:00:00",
  "Contents": "your message text",
  "Attachments": ""
}
```

**Important:** export only your own messages, not full channel logs.

## Commands

### CLI

| Command | Description |
|---------|-------------|
| `python bot.py run` | Run setup if needed, then start the bot |
| `python bot.py setup` | Full setup wizard |
| `python bot.py scan` | Rebuild GIF library from Messages |
| `python bot.py doctor` | Health check (tokens, APIs, archive) |
| `python bot.py status` | Show config and archive stats |
| `python bot.py --fast` | Skip console animations |
| `python bot.py --force` | Force archive rescan on run |

### Discord

| Command | Who | Description |
|---------|-----|-------------|
| `!help` | everyone | Show commands |
| `!clear` | everyone | Reset your conversation context |
| `!reload` | owner | Rebuild archive without restart |
| `!mirror on` / `!mirror off` | owner | Relay DM conversations to your inbox |
| `!start-conv @user [style]` | owner | Open a DM with someone (`friendly`, `wassup`, `rizz`) |
| `!games` | everyone | List mini-games |
| `!8ball <question>` | everyone | Magic 8-ball |
| `!pick a \| b \| c` | everyone | Random choice |
| `!guess start` | everyone | Number guessing game (1–100) |
| `!rizz` | everyone | Random rizz line |
| `!say @user text` | owner | Send a specific DM as the bot |
| `!ignore @user` | owner | Stop auto-replies for someone |
| `!unignore @user` | owner | Resume auto-replies for someone |
| `!mode dm-only` / `!mode all` | owner | Toggle server replies |

The bot replies in DMs and when @mentioned in servers. On servers it may also
reply when someone says its name without a mention (low random chance).
Use `DM_ONLY=1` or `!mode dm-only` to restrict it to DMs only.

Owner commands work in your DM with the bot or in any channel (no @mention needed).
Use `@user` or a numeric user ID for target commands.

## Settings (`user_settings.json`)

Copy from `user_settings.example.json` or let setup create it:

```json
{
  "gif_library_size": 80,
  "gif_min_uses": 2,
  "max_style_examples": 500,
  "cooldown_seconds": 3.0,
  "dm_only": false,
  "ignore_probability": 0.035,
  "name_trigger_probability": 0.10
}
```

## Discord bot setup

1. Create an application in the Discord Developer Portal
2. Create a bot and copy the token
3. Enable **Message Content Intent** under Bot settings
4. Invite the bot with permissions to read/send messages

## Logs

Runtime logs are written to `logs/bot.log` (rotating, max 1 MB x 3 files).

## Tests

```bash
python -m unittest discover -s tests -v
```

## Project layout

```
bot.py              Main entry point and Discord client
archive.py          Message archive scanner and GIF library
setup_cli.py        Setup wizard and console UI
doctor.py           Health checks
status_cli.py       Status command output
settings.py         user_settings.json loader
env_loader.py       .env loader
config.py           Paths and defaults
logging_setup.py    File + console logging
```

## Generated files (not in git)

- `.env`
- `user_settings.json`
- `Messages/`
- `gif_library.json`
- `archive_manifest.json`
- `user_contexts.json`
- `logs/`

## License

MIT — see [LICENSE](LICENSE).
