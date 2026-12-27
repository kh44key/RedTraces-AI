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

### Isolated review of the supplied dark-web module

The reviewed archive stays outside the repository. `scripts/verify_darkweb_module.py`
uses its standalone parser, gate detection, relevance filter and SQLite writer.
Run it in the local collector image with the extracted folder mounted read-only
at `/module`, a private output folder at `/results`, and the script at `/verify.py`.
Use the existing Compose network so the runner can reach the Tor service. Pass
the project's approved public landing pages as a JSON array on standard input.
Run `python -I -B /verify.py` with no inherited API keys or database credentials.

Each run checks one approved HTML landing page per domain. The reader rejects
redirects, downloads and oversized pages. Only redacted summaries are persisted.
Directory references are excluded from the findings. The regular project worker
keeps its own database and collection schedule.

After a successful run, use `python -B scripts/publish_darkweb_summary.py <private-output-folder>`
from the repository to check the database totals and publish aggregate counts in
the Dark web tab. Only category names, counts and the run time reach the browser.
The separate totals may overlap existing records. Findings are unverified leads.

### Telegram qualification and forward tracing

The **Source qualification** tab sends approved public handles to the local
collector. An assessment checks at most 20 recent posts and leaves membership
unchanged. The English language filter is heuristic. The default policy needs
at least five scored posts and at least three posts passing both Social v4
and the CTI context rules. These matches must represent at least 35% of the
sample. These are operational thresholds and do not estimate model accuracy.

**Join if qualified** reruns the checks and requires a Telegram membership
check after a new join. Set `REDTRACES_TELEGRAM_MAX_CHANNELS=500` in the
local root `.env` to enable 500 project monitoring slots. Without this setting
the default remains 20. The ceiling does not change Telegram account limits
or the sample of up to 20 recent posts. An unavailable
model, a protected broadcast or a missing confirmation prevents the collector
from reporting a new monitored membership. A saved check reflects its timestamp.
Manual administration remains separate. Public-history collection does not
imply membership.

#### Resumable public channel review

Run the following from the project root in a local Python environment with the
project dependencies. Each worker runs separately. Use the same private folders
on restart. Only one worker can own a given review checkpoint. Start the normal
history reader and progress writer in the next section to keep totals current.

```powershell
docker compose up -d --no-deps telegram
python -B scripts/telegram_channel_review.py private/channel-review
python -B scripts/telegram_member_history.py private --goal 50000
```

The review defaults to assessment only. For an authorized membership run use
`--join-qualified` on the review command. The worker rechecks eligible posts
before requesting a join, spaces new memberships by at least a minute and obeys
Telegram wait instructions. The source list contains approved public usernames.
Invitations, protected broadcasts and groups are excluded. A worker pause after
an account restriction requires operator review. Never remove the pause to
evade an active limit.

The member history worker asks the existing Telegram service for one older page
at a time using the ignored `private/telegram-bulletins` directory. Only watched,
qualified public broadcasts with verified membership can supply history. The
collector filters and redacts posts before writing the response. Both readers
use the same SQLite post identity and the SQL counts are reconciled by public
channel and message number. A post can appear in both stores and counts once.
The target applies to the combined post count. The public reader separately
has its own history limit. Workers can still receive new posts after the target.

#### Analyst walkthrough

1. In **Threat relevance**, select **Try example** and then **Analyze post**.
   Repeat with **Routine example**. A score of at least 0.53 marks a post relevant.
   This is an uncalibrated relevance score.
2. In **Source qualification**, enable **Presentation mode** before screen sharing.
   Select **New joins** and expand **Show AI decisions**. For a full sample,
   seven of twenty posts must pass both checks. Compare with **Not qualified**.
   Handles and membership controls are hidden in this view only.
3. Use **Verified members** to distinguish previously monitored channels from new
   joins. Previously saved assessments do not have per-post scores until rechecked.
4. **Forward tracing** shows real content. Open it only with an authorized analyst.

**Forward tracing** reads paginated collector records alongside the main store.
It displays a visible channel reference and post number when Telegram provides
them. Hidden or conflicting references stay unavailable. A forward count or
missing header cannot establish the original author or intermediate hops.

Run these checks locally without joining a channel or fitting a model.

- `python -B scripts/verify_telegram_ai.py` compares stored evidence and API records.
- `python -B scripts/verify_social_runtime.py` checks the original corpus fingerprint
  and replays the original English test texts through the loopback API. The API
  normalizes raw text once. The script includes abstentions in the denominator
  and exits nonzero for incomplete coverage. This benchmark does not measure
  performance on current Telegram traffic.
- In PowerShell, `Get-Content -Raw tests/telegram_route_check.py | docker compose exec -T telegram python -B -`
  tests the live classifier with a simulated Telegram client and database.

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
