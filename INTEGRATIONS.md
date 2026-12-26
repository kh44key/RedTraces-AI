# RedTraces AI source integration guide

RedTraces AI is a single CTI workflow: each source collects only authorized
public or account-authorized content, normalizes it into a finding, extracts
IOCs, applies severity scoring, and exposes the resulting intelligence in the
same analyst dashboard.  The platform labels identify the source; they are not
separate applications.

## Where credentials belong

Create or edit the root `.env` file beside `compose.yaml`.  Docker Compose
passes this file to the X, Instagram, Facebook, Telegram, forum, and Unified
CTI services.  Keep `.env` private; do not commit it or paste its contents in
an issue or chat.

```dotenv
# Enable polling only after the corresponding source has been configured.
ENABLE_LIVE_COLLECTION=false

# X / Twitter: authenticated browser session cookies for the approved account.
X_USERNAME=your_x_username
X_AUTH_TOKEN=replace_with_auth_token_cookie
X_CT0=replace_with_ct0_cookie

# Instagram: an Instaloader session file is preferred.  A password is only a
# fallback when no session file is available.
PKCERT_IG_USER=your_instagram_username
PKCERT_IG_SESSIONFILE=/data/instagram.session
# PKCERT_IG_PASS=only_if_you_choose_password_login

# Facebook: absolute container path to a Netscape-format cookies.txt file.
PKCERT_FB_COOKIES=/data/facebook-cookies.txt

# Existing advanced Telegram pipeline.
TELEGRAM_API_ID=your_numeric_api_id
TELEGRAM_API_HASH=your_api_hash
REDTRACES_TELEGRAM_CHANNELS=approved_public_channel_1,approved_public_channel_2
```

For a preferred Instagram session or Facebook cookies file, copy the file once
into the named collector volume after its container has started:

```powershell
docker cp .\private\instagram.session redtraces-ai-instagram-1:/data/instagram.session
docker cp .\private\facebook-cookies.txt redtraces-ai-facebook-1:/data/facebook-cookies.txt
```

Set `ENABLE_LIVE_COLLECTION=true` only after credentials and monitored sources
are in place. Restart the collectors you configured:

```powershell
docker compose up -d --build twitter instagram facebook telegram redtraces-telegram
```

Use the source-specific API to add monitored profiles, pages, groups, hashtags,
or channels.  Each collector exposes a small operator UI/API on localhost:

| Source | Local endpoint | Purpose |
| --- | --- | --- |
| X / Twitter | `http://localhost:8102` | Manage approved X accounts and review collected findings. |
| Facebook | `http://localhost:8103` | Add approved public pages/groups and review findings. |
| Instagram | `http://localhost:8104` | Add approved public profiles or hashtags and review findings. |
| Telegram | `http://localhost:8101` | Configure the legacy collector; the advanced pipeline feeds the Intelligence Hub. |
| Forums / dark-web intake | `http://localhost:5000/docs` | Submit normalized, reviewed findings to the shared forum feed. |

## Dark-web sources

The local `forums` service is the supported, safe operational path in this
combined Docker stack.  It receives reviewed information from an approved
provider, internal analyst review, or a compliant connector and places it in
the same CTI feed as social-source findings.

Send a finding to `POST http://localhost:5000/api/alerts` with the
`X-API-Key` header set to `UNIFIED_CTI_API_KEY` from `.env`:

```json
{
  "url": "https://approved-source.example/report/123",
  "page_title": "Credential exposure report",
  "content_snippet": "Reviewed report contains a suspicious domain and SHA-256.",
  "matched_keywords": ["credential leak", "malware"],
  "severity": "HIGH",
  "score": 88
}
```

The local Docker override mounts the ignored directory `private/darkweb`
read-only into the dark web collector. Use `private/darkweb/.env` for additional
approved public security bulletins. Set `DARKWEB_EXTRA_TARGETS=` followed by
comma-separated full HTTP or HTTPS URLs on a single line. Supply the v3 onion
hostname and a public landing page path only. Credentials, fragments, query
strings, redirects and attachments are refused. The reader checks the list at
the start of each cycle. Existing valid entries in the legacy `DARKWEB_TARGETS`
remain enabled. An empty extra list preserves the legacy sources.

The Docker override keeps metadata-only mode enabled. It uses Tor for a single
landing page per source. It does not sign in or discover additional pages.
Accepted claims retain a redacted reference locally. Source addresses stay
out of the published reports. The first setup requires a running
`redtraces-tor` service and `docker compose up -d redtraces-darkweb`.

### Public Telegram history and optional bot

Use `REDTRACES_TELEGRAM_CHANNELS` in the root local `.env` for approved handles.
The public reader ignores invitation links, refuses redirects and saves only
filtered, redacted security text. Collection is separate from model fitting.
The Python environment needs requests, Beautiful Soup, lxml and SQLite.

For a new local setup, run the following from the repository root in separate
terminals. Reuse the same database on restart and run only one copy of each
worker. The dashboard progress writer also requires the running Docker databases.

```sh
python -B scripts/telegram_history.py private/telegram_news.sqlite3 --continuous --pages 50000
python -B scripts/telegram_progress.py private --watch
```

This command is bounded to 50,000 page iterations or 50,000 saved public
history posts. It saves cursors and backs off after network failures. Access
restrictions halt collection and persist the cooldown. The counter combines unique
channel and post IDs across the SQL stores and public history. Its published JSON
contains totals and keyword frequencies only. If the timestamp stops advancing, check the worker logs.
The local Compose override runs Auto-discovery with public HTTPS publisher feeds and
no paid search API. The source keeps its historical records. The Telegram tab
provides searchable per-term counts. Each post can match multiple terms.

For new posts from channels you administer, create a dedicated bot through
[BotFather](https://t.me/BotFather), have each channel administrator add it, and
put its token in `private/telegram-bot/.env` as `TELEGRAM_BOT_TOKEN`. Use a fresh
bot with no webhook or other polling process. Run
`python -B scripts/telegram_bot_reader.py private/telegram_news.sqlite3`.
Only approved public channel text is processed. Bots cannot join channels or
retrieve prior history on their own. Never paste a token or OTP into chat.

## Verify the end-to-end flow

1. Open `http://localhost:5174` (or the configured `DASHBOARD_PORT`, such as 3500).
   Select **Live** to use connected data, then choose a source view.
2. Add an approved monitored target in one collector UI.
3. Allow a poll cycle, then review its finding and extracted indicators.
4. Use **Overview**, **IOC explorer**, **Source correlation**, and **STIX store**
   to review loaded indicators, source context, and processed artifacts.

The dashboard defaults to a clearly labelled synthetic Demo workspace. A shared
frontend-only tunnel does not expose the loopback-only collector APIs, so remote
viewers should use Demo mode. Do not expose collector or database ports to share
the presentation.

The current X, Instagram, and Facebook collectors are session-based adapters;
their code does not consume official X or Meta Graph API keys. Do not add those
keys expecting these adapters to use them. A future official-API connector can
be added alongside these adapters if you have an approved developer account.

All collection must comply with the platform's terms, your account permissions,
and applicable law. Use only approved public sources and accounts you control.
