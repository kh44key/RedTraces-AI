# RedTraces Social v14.1

## Analyst demonstration

Open the local [dashboard](http://localhost:5174/) and enable presentation mode.

1. **AI decisions** shows the latest anonymized sample for each channel. Expand a case for the SecureBERT ensemble score, CTI context and final action. A channel needs at least five scored posts. At least three posts and 35% of the sample must pass both checks. Telegram must separately confirm membership. A recheck can show a different sample from the one that prompted the join.
2. **Noise filtering** separates saved Telegram predictions from the paired synthetic library. The library has no human threat labels.
3. **IOC explorer** shows provider availability, last response and saved evidence. Use only approved public observables for manual checks. **Priority scoring** uses the latest conclusive response per provider within a day. Missing results cannot establish safety. A dated DROP snapshot cannot add priority points.
4. **Model evaluation** compares all 2,215 original validation rows. Export metrics for the full comparison.

## Local enrichment

Use the project root `.env` file. Leave credentials out of version control. Apply updates with `docker compose up -d --no-deps --no-build redtraces-api`. Confirm status using `GET /api/intelligence/ioc-reputation/providers`. A configured key still requires a successful lookup to confirm access.

| Provider | Local setting | Evidence |
|---|---|---|
| [AbuseIPDB](https://docs.abuseipdb.com/api/v2) | `ABUSEIPDB_API_KEY` | IP abuse confidence and report counts |
| [VirusTotal](https://docs.virustotal.com/reference/ip-info) | `VIRUSTOTAL_API_KEY` | Existing IP report and engine counts |
| [AlienVault OTX](https://otx.alienvault.com/api) | Public context or `OTX_API_KEY` | Pulse count |
| [RIPEstat](https://stat.ripe.net/docs/data-api/api-endpoints/network-info.html) | Public context | Route and network context |
| [Spamhaus DROP](https://www.spamhaus.org/blocklists/do-not-route-or-peer/) | Public context | Local membership test against a downloaded feed |
| GreyNoise | `GREYNOISE_API_KEY` | IP classification |
| URLhaus | `URLHAUS_AUTH_KEY` | Existing URL reports |
| IPQS | `IPQS_API_KEY` | URL risk flags |

`IOC_PUBLIC_CONTEXT_ENABLED=true` enables the public sources. The automatic worker defaults to local DROP matching. Keep `IOC_AUTO_EXTERNAL_IPS=false` and `IOC_AUTO_URLS_ENABLED=false` unless you have separate authorization to share ongoing observables. A bounded one-time lookup does not change these switches. Manual checks send the typed observable to the enabled providers for its type. Never enter sensitive links. Provider calls have timeouts, no redirects, cooldowns and separate local and external cache entries. The reputation panel uses 40 points per positive provider, capped at 100. The separate priority queue limits the reputation contribution to 30 points.

## Evaluation protocol

The deployed Social v4 system uses 9,229 labeled CyberTweets. Its auxiliary component uses 1,391 examples. The experiments below started from frozen Social v6. Both fitted v14.1 specialists used the same 4,438 approved training examples and a separate output directory. An existing text rule split 32 training negatives into a third class for comparison. The 663 review-only items stayed excluded. The test labels were not scored.

The first retrieval index retained 8,540 Telegram posts. A later snapshot contained 21,044 posts of which 12,673 were scored. Screening removed 92 protected matches and 1,176 duplicates, leaving 11,405 for similarity search. A separate index retained 4,814 synthetic examples with at most one vote per masked template. Model-generated labels enter only the retrieval step. Human reference labels determine accuracy. The prediction hashes are saved before computing metrics. The 1,682 decisions outside the difficult segment are immutable.

| Run | Correct | TP | FP | FN | Hard correct | Fixed | Broken |
|---|---:|---:|---:|---:|---:|---:|---:|
| Frozen v6 | 1,924 | 886 | 157 | 134 | 350 | 0 | 0 |
| v14 dual retrieval with threat guard | 1,921 | 887 | 161 | 133 | 347 | 1 | 4 |
| v14.1 dual retrieval with negative guard | 1,923 | 883 | 155 | 137 | 349 | 2 | 3 |
| v14.1 binary semantic guard | 1,919 | 889 | 165 | 131 | 345 | 3 | 8 |
| v14.1 three classes semantic guard | 1,919 | 889 | 165 | 131 | 345 | 3 | 8 |

The accuracy requirement is 1,994 correct, with at least 886 true positives and 420 correct including 192 true positives on the difficult segment. No new run passed. Reused validation cannot establish field accuracy. A useful next dataset would include independently adjudicated promotions and ordinary security discussion alongside confirmed threats, grouped by event, source and time before training. Keep an unseen test period separate.

## Local replication

The private run requires the original approved inputs, frozen v6 features, v7 split manifest, local v9 votes, paired synthetic SQLite store, Telegram history and the corresponding score cache. The cache and checkpoints remain private. From the project root set `PYTHONPATH` to include `redtraces-core` and `scripts`. Use the same UTC cutoff for both commands.

```powershell
python -B scripts/score_saved_news.py "$data\atlas-20261226\social\telegram_news.sqlite3" "$run\scores.sqlite3" --through $cutoff
python -B scripts/social_v14_retrieval.py $data "$run\new-trial" --private-cache "$run\scores.sqlite3" --through $cutoff --fit-text
```

The second command refuses to overwrite a trial. The dashboard ships only aggregate reports. Run `python -B tests/review_lab_check.py "$run\demo"` followed by `python -B scripts/export_social_v14.py $run` with the populated local dashboard to create an offline analyst briefing.
