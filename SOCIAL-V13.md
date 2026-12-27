# Social v13 review and validation

The live local pipeline uses Social v4. Its four components are SecureBERT (55%), a text SVM (20%), a nine-neighbor classifier (20%) and an auxiliary SVM (5%). The main labeled training split has 9,229 English CyberTweets, including 4,120 relevant posts. The auxiliary model used 1,391 examples. The original 2,549 validation rows become 2,215 after excluding normalized matches to the historical test set. The test set has 2,550 rows. No checkpoint was replaced.

## Analyst walkthrough

1. Open **AI decisions** in the local dashboard. Keep presentation mode enabled for screen sharing. Compare the strongest double matches for a Telegram-confirmed join and a skipped broadcast. Use **Show AI decisions** for the full sample. The bar of colored marks represents individual posts in recency order.
2. Select **Try example** and **Analyze post**, then repeat with **Routine example**. Scores measure relevance. A score of 0.53 or above counts as an AI match. Joining additionally requires at least five scored posts and double matches on at least three posts and 35% of the entire sample. The collector checks actual membership on Telegram. A skipped broadcast does not cause a departure.
3. Open **Priority scoring**, select a platform and inspect a post for its point breakdown. These are analyst review priorities. Case-level scoring uses separate reputation and correlation evidence. **Noise filtering** groups normalized repeats, limited context, saved low-relevance decisions and promotions. It retains source records. The separate Telegram news snapshot overlaps the main feed and should never be added to it.
4. **Dataset library** shows paired synthetic records and seven masked template scores. The raw and cleaned versions share 5,000 IDs. One URL masks part of its path as well as the scheme. That mapping remains flagged. No threat labels were inferred from platform, IP address or URL.
5. **Model evaluation** → **Social v13** shows all 18 new runs. The exported metrics also contain 40 earlier comparisons. The search leads in the Instagram, Facebook and X views remain labeled with their actual collection method.

## Validation

All 18 experiments retained all 2,215 validation decisions. Each preserved 1,682 frozen outputs and limited changes to the 533 difficult examples. The experimental training runs used the approved 4,438 examples, with 912 positives. One separate fit used an additional 4,832 screened, masked texts for vocabulary and IDF only. The labeled training pool stayed the same. Other comparisons used text rules, cached local Qwen3 and DeBERTa votes, normalization variants and fresh local DeBERTa inference with three hypotheses. Validation labels and business flags were used only for metrics and consistency checks. The 663 review records remained outside training. The historical test was not rescored.

| Reused validation | Correct | Accuracy | TP | FP | FN | Difficult correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen Social v6 | 1,924 | 86.86% | 886 | 157 | 134 | 350 |
| v13 general discussion | 1,925 | 86.91% | 884 | 154 | 136 | 351 |

The top exploratory result corrected three false alarms and missed two additional threats. It falls 69 correct predictions and two true positives short of the overall requirements. No candidate met the promotion criteria. This reused benchmark is unsuitable for independent field claims. The next training set should pair real, authorized, independently annotated incidents with similar general discussion and commercial posts. Keep whole campaigns, duplicate templates and source families on one side of each split.

## Local operations

Run from the repository root using the existing Python 3.12 research environment. Include the repository's redtraces-core and scripts directories on PYTHONPATH. Use the trusted local runtime and a running API on loopback port 8200. These examples use PowerShell variables for local folders. Keep the private run folder outside Git. Choose a fresh folder for new experiments. Do not run duplicate scoring workers against a shared cache.

```powershell
npm.cmd run check:dashboard
npm.cmd run build:dashboard
python -B scripts/import_platform_pairs.py "$HOME\Downloads" "$run" --classify-templates
python -B scripts/score_indexed_social.py "$run"
python -B scripts/score_saved_news.py "$newsDatabase" "$privateCache"
python -B scripts/social_v13.py "$dataRoot" "$run"
python -B scripts/social_v13_nli.py "$dataRoot" "$run"
python -B scripts/social_v13_stability.py "$dataRoot" "$run"
python -B scripts/publish_social_v13.py "$dataRoot" "$run"
npm.cmd run build:dashboard
```

The experiment scripts require the existing private training manifests, frozen v6 features, ordered v9 votes, local NLI weights and original split files. A clean public checkout contains aggregate results only. The publisher checks every full prediction array, frozen decision and metric before exporting aggregate results. Never publish the private caches, SQL stores, raw CSVs, inference lookup file or Telegram settings.
