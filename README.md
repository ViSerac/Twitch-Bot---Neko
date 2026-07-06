# NekomancerMeow 🐱

A feature-packed Twitch chat bot built with Python `asyncio`, [twitchAPI](https://github.com/Teekeks/pyTwitchAPI) and PostgreSQL. It runs an AI chat personality, a full gacha/RPG mini-game (Emotemon), a gambling economy, image generation and ~160 chat commands.

> Heads up: this bot was written for a specific community and its humor is unapologetically adult. Content lives in data structures (word lists, templates, balance tables) so it's easy to tune.

## Features

- **AI personality** — mention the bot and it replies in character, powered by a local LLM through [Ollama](https://ollama.com/) (default `qwen3:8b`). Short-term conversation memory is kept in Postgres. Also drives `!nekoask`, `!riddle`, `!zoomerfy`, `!analyze` and fake weather reports.
- **Emotemon** — a chat-wide gacha/RPG: emotes spawn hourly to be captured, level up, ascend tiers, hold items, breed into rare emotes, and fight hourly bosses with per-boss special abilities, MVP scoring, loot tables and a player-driven market (~45 commands).
- **Gambling** — pooled `!gamble` rounds with rare payout multipliers and win-streak bonuses, plus full multiplayer `!blackjack` (dealer AI, 6-card Charlie, natural payouts). Chatting passively earns points.
- **Image generation** — `!nekoimg` creates images via Google Gemini with style presets and reference-photo tokens, uploads to S3 and a public image host, with daily quotas and cost tracking.
- **Moderation** — role system (god/admin/giga/banned) backed by Postgres, per-channel command toggles, outgoing-message content filter (word lists + spam-pattern regexes), rate limiting and a hard fail-safe that silences the bot while the channel is live.
- **Utilities** — weather, dad jokes (deduped), reminders delivered when the target next chats, chat-log "meters", text transforms, and a pile of community easter eggs.

## Architecture

```
main.py                  # entrypoint
neko/
├── bot.py               # bootstrap: auth, chat setup, tasks, registration
├── config/              # settings (env-based), prompts, moderation lists
├── core/                # logging, send pipeline, cooldowns, rate limits, chat filter
├── db/                  # asyncpg pooling (per event loop) + persistence helpers
├── integrations/        # ollama, gemini, s3, moonmoon.chat, jokes, render sync
├── commands/            # all chat commands, one module per domain
│   └── emotemon/        # the mini-game: models, world, spawns, battles, economy
├── events/              # on_message pipeline
├── tasks/               # live-status polling, offline spawn sequence
└── web/                 # headless OAuth server
scripts/init_db.py       # creates all Postgres tables
```

All state that matters is persisted: roles, cooldowns, economy and reminders in **PostgreSQL**; Emotemon world data in **JSON with atomic writes**, rotating local backups and S3 uploads.

## Setup

Requirements: Python 3.10+, PostgreSQL, an [Ollama](https://ollama.com/) server for the AI features (optional but recommended).

```bash
git clone <this repo>
cd TwitchBot-Neko
python -m venv .venv && .venv/Scripts/activate   # Windows
pip install -r requirements.txt

cp .env.example .env      # fill in your credentials
python scripts/init_db.py # create the database tables
python main.py
```

On first run the bot starts a local OAuth server and prints a URL — open it once in a browser to authorize the bot account. The refresh token is persisted, so subsequent starts are fully headless.

### Configuration

Everything is configured through environment variables (see [.env.example](.env.example)):

| Variable | Purpose |
|---|---|
| `CLIENT_ID` / `CLIENT_SECRET` | Twitch app credentials |
| `CHANNELS` | Comma-separated channels to join |
| `DATABASE_URL` (or `DB_*`) | PostgreSQL connection |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | Local LLM server for AI features |
| `GEMINI_API_KEY` | Google Gemini for `!nekoimg` |
| `WEATHER_API_KEY` | OpenWeatherMap for `!weather` |
| `AWS_*` / `S3_BUCKET` | S3 backups and image uploads (optional) |
| `RENDER_DATABASE_URL` | External gamble leaderboard sync (optional) |
| `NEKO_BASE_PATH` | Where runtime data lives (defaults to `data/runtime/`) |

No secrets are hardcoded anywhere in the codebase.

## Notes on the rewrite

This is a ground-up reorganization of a bot that grew organically into a single 12,500-line file. The rewrite keeps full feature parity while:

- splitting everything into focused modules with one command registry;
- moving all credentials to environment variables;
- unifying the DB retry logic, send pipeline and cooldown systems;
- replacing 7 copy-pasted "meter" commands with one parameterized factory;
- fixing a handful of latent bugs found during the port (e.g. `!unbanuser` never actually unbanned anyone).
