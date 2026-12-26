# RedTraces social collection and evaluation

The dashboard uses a 26 December 2026 snapshot. The [platform counts](social-collection.csv) include UTC timestamps. The live analysis panel uses the local Social v4 API. The [evaluation table](social-evaluation.csv) compares saved predictions on a different set.

## What the counts mean

| Collection | Count | Unit |
| --- | ---: | --- |
| Research archive | 111,559 | Distinct normalized message texts, including 75,567 Telegram and 35,992 X |
| Direct collection | 7,920 | 7,193 Telegram messages and 727 Reddit posts or comments |
| Publisher feeds | 12,638 | Bluesky posts, with 12,388 distinct cleaned texts |
| Telegram preview metadata | 172 | Additional observations after matching 1,621 stored post IDs at 18:59:29 UTC |
| Auto-discovery | 19,121 | Public feed and search records in this snapshot. Kept separate from direct social posts. |
| Dark web | 156 | Local historical metadata records, including one addition since the last report |
| Indicator inventory | 213,871 | Rows in 21 workbooks, representing 153,017 distinct identifiers |

Only the research archive exceeds 100,000 texts. These groups have different units and may overlap. Summing them would overstate the number of distinct social messages. The direct count includes zero primary Facebook, Instagram and X posts in this snapshot. It excludes indexed search hits, forum and dark web records, preview metadata and autodiscovery. Telegram public previews were available for 169 of 334 configured public handles. No private invitations are published.

The direct snapshot at 18:58 UTC combined 2,342 stored Telegram posts with 4,991 redacted public history posts. It removed 140 shared channel and message IDs. An ID counts once even when the same post appears through multiple readers. Different posts can contain the same text. Public history was still being collected at export time. The preview and keyword audits run separately as new posts arrive. The dashboard on this computer refreshes the aggregate Telegram count from local storage. The packaged figures are a fixed snapshot.

The research checks verified each input against the expected digest and row count. The parser applies Unicode NFKC, case folding and whitespace normalization, then compares hashes across the three files in the order below. Of 114,637 input rows, 3 were blank and 3,075 repeated earlier text. Exact matching does not identify paraphrases. Counts do not imply that each post describes a genuine threat.

## Data provenance and use

| Source | Rows | Newly distinct texts | Use |
| --- | ---: | ---: | --- |
| [TelePhish](https://github.com/minaerfan/TelePhish) | 58,209 | 55,239 | Academic research only. Obtain from the authors and follow their license. Redistribution is prohibited. |
| [Telegram spam and ham](https://huggingface.co/datasets/thehamkercat/telegram-spam-ham) | 20,348 | 20,328 | Consult the dataset card for the declared license. Spam labels describe a different task from CTI relevance. |
| [CybAttT](https://github.com/HudaLughbi/CybAttT) | 36,080 | 35,992 | English cyberattack tweets. Review source terms and platform rights before any further use. |

TelePhish citation — M. Erfan, P. Branco and G.-V. Jourdan, “Comparing Macro and Micro Approaches for Detecting Phishing Where It Spreads,” 2025 22nd Annual International Conference on Privacy, Security and Trust (PST).

The workbook inventory comes from [OPTIMA-CTI](https://github.com/OPTIMA-CTI/Telegram-CTI/tree/d837e3bc6baa69f999a4c0509d74c8c15bf4d214). The public preview keeps CVE identifiers and substitutes neutral IDs for other indicators. It contains 52,459 distinct CVEs and 100,558 distinct other indicators. Of those CVEs, 1,031 matched the [CISA KEV catalog](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) at snapshot time.

The release contains aggregate statistics and masked inventory entries. Raw research files, posts, account data, local credentials, model weights and private invitations stay outside Git. The local academic v11 run used two archive files for separate prediction tasks. CybAttT was counted only. Review-only annotations remain separate from approved training data.

## Evaluation

The frozen Social v6 baseline made 1,924 correct predictions on 2,215 reused validation records with 100% coverage. Precision was 84.95%, threat recall 86.86% and F1 85.89%. It recorded 886 true positives, 1,038 true negatives, 157 false positives and 134 false negatives. It got 350 of the 533 difficult records right, including 192 true positives.

The 40 recorded configurations include the baseline and prior experiments. No candidate improved the overall correct count. The v9 consensus recovered 25 mistakes and introduced 27, with 905 true positives and 178 false positives. Business-related false positives grew from 84 to 98. The production model was preserved.

Strictly above 90% requires 1,994 correct decisions, a net gain of 70. The 92% goal requires 2,038, a gain of 114. Passing also requires at least 886 overall true positives, full coverage, 420 correct in the difficult subset and 192 true positives there. The CSV reports fractions, with `gap` measured in additional correct decisions to cross 90%. Reused validation results do not establish field accuracy. The local analyzer reports Social v4's separate stored test result of 84.94% on 2,550 examples.

### Social v11 experiment

The experiment used 4,438 approved CTI records, including 912 positives. It left 1,682 decisions unchanged and reevaluated the 533 records within 0.20 of the frozen threshold. The shared split audit excluded the 663 review-only records. The test split was used only to screen for overlap. It was never scored. All 2,215 validation records remained in the evaluation. Business flags were read for diagnostics after prediction.

The two Telegram datasets have different labels. Separate models estimate phishing and spam signals. A CTI classifier trained on the approved examples uses those signals alongside text. No live history, bot messages, private discussions or unverified X training data were used. The archive screen removed unsuitable lengths, duplicates, conflicting labels and matches to protected examples. It also checked normalized character similarity at 0.86.

| Auxiliary task | Source rows | Used by that task | Positive labels |
| --- | ---: | ---: | ---: |
| Phishing | 58,209 | 46,874 | 1,178 |
| Spam | 20,348 | 18,794 | 5,873 |

| Configuration | Correct | Threats detected | False positives | Missed threats | Fixed | Introduced |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen v6 | 1,924 | 886 | 157 | 134 | 0 | 0 |
| Text control | 1,904 | 885 | 176 | 135 | 16 | 36 |
| Both auxiliary tasks | 1,905 | 885 | 175 | 135 | 17 | 36 |
| High confidence | 1,910 | 889 | 174 | 131 | 12 | 26 |
| Context agreement | 1,916 | 891 | 170 | 129 | 7 | 15 |

The high-confidence variant detected three additional threats and raised 17 additional false alerts. The difference between the two-task variant and the text control was one correct decision. Neither result supports replacing the existing model. Four inference-only context rules were also checked against the same frozen reference. See the CSV for all nine v11 comparisons and the difficult subset.

For a follow-up, obtain independently reviewed examples of threat reports, commercial security announcements and unrelated messages, with training rights, date and a stable incident or repost group. Collect clear negative examples that mention attack terms. Reserve a later period for independent evaluation before model selection. Keep live unlabeled posts outside the training set until reviewed.

The experiment entry points are `scripts/social_v11.py` and `scripts/social_context.py`. They require the local protected validation artifacts, approved training files and a fresh output folder. Run with the project root as the working directory and `redtraces-core` on `PYTHONPATH`. The scoring utility `scripts/atlas_evaluation.py` accepts the snapshot directory followed by both experiment output directories. It verifies saved decisions against the locked validation reference.

### Social v12 experiment

The new source was [CTI-ANN by bigbases](https://github.com/bigbases/CTI-ANN/tree/d68ba901fd9078827f2c7cfec2857f1e1386616c/datasets), from *CTI-ANN: A Self-Training-Based Annotation Framework with Tailored Augmentation for Cyber Threat Intelligence Posts*. The [data license](https://creativecommons.org/licenses/by/4.0/) permits adaptation with attribution. Each example is a summary. The labels in this file come from self-training. The program interprets the file's CSI-Positive and CSI-Negative labels as positive and negative for the auxiliary CTI task. The repository documentation spells this prefix CTI.

The filtered corpus used 76,337 of 99,789 rows, including 16,862 weak positives. ID collisions, overlaps with the manual corpus, length limits, repeated or conflicting texts, incident and template matches and close variants of protected examples were screened before fitting. These machine-labeled rows had weight 0.15 compared with 1.0 for 4,438 approved CTI rows. The ten comparisons combined a word SVM, a character SVM, logistic regression, median scores or agreement with the existing reference on its 533 uncertain examples. No new messages or protected validation, test or review-only records were used as training examples.

The strongest new variant (word SVM with a 0.05 score adjustment) correctly classified 1,904 of 2,215 records, or 85.96%. It corrected 15 errors and introduced 35. Relative to v6, it detected seven more threats but raised 27 additional false alarms. All ten v12 variants kept full coverage. These figures come from the same reused validation cohort.

The local experiment script is `scripts/social_v12.py`. It validates the pinned input file and data license, records settings, stores checkpoints separately and saves decisions before using labels for evaluation. Raw data and checkpoints remain local.

## Run the dashboard

Use Node.js 22.13 or later. From the repository root run

```sh
npm ci
npm run check:dashboard
npm run build:dashboard
node scripts/dashboard-server.mjs outputs/dashboard-static 5174 127.0.0.1
```

Open [the dashboard](http://localhost:5174/). Choose a free port if the Docker dashboard already uses 5174. Embedded statistics and inventory previews are supplied with the checkout. Live services require local configuration, databases and separately provisioned model weights. See [integration setup](../INTEGRATIONS.md). The interactive analyzer uses the local API on port 8200.

Run `python -B scripts/export_social_reports.py` to verify the saved totals and recompute the CSV tables from the two published JSON snapshots. This check requires no access to the messages or network. It validates the arithmetic of aggregate scores. Reproducing individual predictions requires the protected evaluation inputs and model files.
