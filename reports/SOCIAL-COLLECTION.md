# RedTraces social collection and evaluation

The dashboard uses a 26 December 2026 snapshot. The [platform counts](social-collection.csv) include UTC timestamps. The live analysis panel uses the local Social v4 API. The [evaluation table](social-evaluation.csv) compares saved predictions on a different set.

## What the counts mean

| Collection | Count | Unit |
| --- | ---: | --- |
| Research archive | 111,559 | Distinct normalized message texts, including 75,567 Telegram and 35,992 X |
| Direct collection | 3,050 | 2,323 Telegram messages and 727 Reddit posts or comments |
| Publisher feeds | 10,595 | Bluesky posts, with 10,365 distinct cleaned texts |
| Telegram public previews | 1,711 | Additional metadata observations after matching 82 existing post IDs |
| Indicator inventory | 213,871 | Rows in 21 workbooks, representing 153,017 distinct identifiers |

Only the research archive exceeds 100,000 texts. These groups have different units and may overlap. Summing them would overstate the number of distinct social messages. The direct count includes zero primary Facebook, Instagram and X posts in this snapshot. It excludes indexed search hits, forum and dark web records, preview metadata and autodiscovery. Telegram public previews were available for 169 of 334 configured public handles. No private invitations are published.

The research checks verified each input against the expected digest and row count. The parser applies Unicode NFKC, case folding and whitespace normalization, then compares hashes across the three files in the order below. Of 114,637 input rows, 3 were blank and 3,075 repeated earlier text. Exact matching does not identify paraphrases. Counts do not imply that each post describes a genuine threat.

## Data provenance and use

| Source | Rows | Newly distinct texts | Use |
| --- | ---: | ---: | --- |
| [TelePhish](https://github.com/minaerfan/TelePhish) | 58,209 | 55,239 | Academic research only. Obtain from the authors and follow their license. Redistribution is prohibited. |
| [Telegram spam and ham](https://huggingface.co/datasets/thehamkercat/telegram-spam-ham) | 20,348 | 20,328 | Consult the dataset card for the declared license. Spam labels describe a different task from CTI relevance. |
| [CybAttT](https://github.com/HudaLughbi/CybAttT) | 36,080 | 35,992 | English cyberattack tweets. Review source terms and platform rights before any further use. |

TelePhish citation — M. Erfan, P. Branco and G.-V. Jourdan, “Comparing Macro and Micro Approaches for Detecting Phishing Where It Spreads,” 2025 22nd Annual International Conference on Privacy, Security and Trust (PST).

The workbook inventory comes from [OPTIMA-CTI](https://github.com/OPTIMA-CTI/Telegram-CTI/tree/d837e3bc6baa69f999a4c0509d74c8c15bf4d214). The public preview keeps CVE identifiers and substitutes neutral IDs for other indicators. It contains 52,459 distinct CVEs and 100,558 distinct other indicators. Of those CVEs, 1,031 matched the [CISA KEV catalog](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) at snapshot time.

The release contains aggregate statistics and masked inventory entries. Raw research files, posts, account data, local credentials and private invitations stay outside Git. These research datasets were used for counting only. Training requires permission and labels aligned with the CTI task. Review-only annotations remain separate from approved training data.

## Evaluation

The frozen Social v6 baseline made 1,924 correct predictions on 2,215 reused validation records with 100% coverage. Precision was 84.95%, threat recall 86.86% and F1 85.89%. It recorded 886 true positives, 1,038 true negatives, 157 false positives and 134 false negatives. It got 350 of the 533 difficult records right, including 192 true positives.

The 21 recorded configurations include the baseline and prior experiments. No candidate improved the overall correct count. The v9 consensus recovered 25 mistakes and introduced 27, with 905 true positives and 178 false positives. Business-related false positives grew from 84 to 98. The production model was preserved.

Strictly above 90% requires 1,994 correct decisions, a net gain of 70. The 92% goal requires 2,038, a gain of 114. Passing also requires at least 886 overall true positives, full coverage, 420 correct in the difficult subset and 192 true positives there. The CSV reports fractions, with `gap` measured in additional correct decisions to cross 90%. Reused validation results do not establish field accuracy. The local analyzer reports Social v4's separate stored test result of 84.94% on 2,550 examples.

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
