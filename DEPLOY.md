# Story Architect Deploy

## Local env

Copy `.env.example` to `.env` and fill:

```env
TELEGRAM_BOT_TOKEN=
ALLOWED_TELEGRAM_IDS=
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5-mini
DATABASE_PATH=./data/story_architect.sqlite3
```

`ALLOWED_TELEGRAM_IDS` is comma-separated, for example:

```env
ALLOWED_TELEGRAM_IDS=123456789,987654321
```

## Coolify

Use Public Repository or GitHub App.

Build Pack:

```text
Docker Compose
```

Docker Compose Location:

```text
/docker-compose.yml
```

Production environment variables:

```env
TELEGRAM_BOT_TOKEN=
ALLOWED_TELEGRAM_IDS=
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5-mini
DATABASE_PATH=/app/data/story_architect.sqlite3
```
