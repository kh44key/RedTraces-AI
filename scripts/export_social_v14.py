"""Export a public, aggregate-only analyst briefing. Run from the repository root."""
import argparse
import base64
import csv
import html
import json
from collections import Counter
from pathlib import Path
from urllib.request import ProxyHandler, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def evidence():
    endpoint = "http://127.0.0.1:8200/api/intelligence/ioc-reputation/history?limit=100"
    with build_opener(ProxyHandler({}), NoRedirect()).open(endpoint, timeout=12) as stream:
        items = json.load(stream)["items"]
    latest = {}
    for item in items:
        if item.get("observable_type") != "ip":
            continue
        for row in item["providers"]:
            if row["status"] in {"received", "no_record", "stale_snapshot"}:
                latest.setdefault((item["observable"], row["provider"]), row)
    totals = Counter()
    for (_, name), row in latest.items():
        if name not in {"Spamhaus DROP", "RIPEstat", "AlienVault OTX", "AbuseIPDB", "VirusTotal", "GreyNoise"}:
            continue
        totals[name + " " + row["status"]] += 1
        details = row.get("evidence", {})
        if name == "Spamhaus DROP" and row["status"] == "received" and details.get("listed"):
            totals["DROP matches"] += 1
        if name == "AlienVault OTX" and details.get("pulse_count", 0) > 0:
            totals["IPs mentioned in OTX pulses"] += 1
    return totals


def export(folder):
    static = Path("outputs/dashboard-static")
    summary = {}
    for src, fields in (
        ("telegram-review", "updated configured processed qualified verified joined watched scored unavailable"),
        ("telegram-progress", "database history overlap telegram distinct_history_text"),
    ):
        raw = read(static / (src + ".json"))
        for k in fields.split():
            summary[k] = int(raw[k])
    if summary["database"] + summary["history"] - summary["overlap"] != summary["telegram"]:
        raise ValueError("Telegram totals do not reconcile")
    summary["count_utc"] = read(static / "telegram-progress.json")["checked"]
    summary["providers"] = evidence()
    dest = folder / "briefing"
    dest.mkdir(exist_ok=True)
    (dest / "summary.json").write_text(json.dumps(summary, indent=2))
    runs = []
    for filename, title in (("social-v14", "v14"), ("social-v14-refresh", "v14.1")):
        data = read("app/" + filename + ".json")
        for row in data["results"]:
            if row["name"] == "Frozen v6" and runs:
                continue
            runs.append(dict(row, name=row["name"] if not runs else title + " / " + row["name"]))
    for r in runs:
        if (r["n"], r["coverage"], r["tp"] + r["tn"], r["correct"] + r["fp"] + r["fn"]) != (
            2215, 1, r["correct"], 2215
        ) or r["fixed"] - r["broken"] != r["correct"] - 1924:
            raise ValueError("Metric inconsistency")
    with (dest / "comparisons.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(runs[0]))
        writer.writeheader()
        writer.writerows(runs)
    def metric(label, value):
        return f"<article><small>{html.escape(label)}</small><strong>{value:,}</strong></article>"
    cards = "".join(metric(label, summary[k]) for k, label in (
        ("telegram", "Unique Telegram posts"), ("processed", "Handles checked"),
        ("qualified", "CTI qualified"), ("joined", "New joins"), ("verified", "Verified members")
    ))
    provider = "".join(f"<li>{html.escape(k)} <b>{v}</b></li>" for k,v in sorted(summary["providers"].items()))
    def result(r):
        cells = [html.escape(r["name"]), f'{r["accuracy"]:.2%}', f'{r["precision"]:.2%}',
                 f'{r["recall"]:.2%}', f'{r["f1"]:.2%}', r["fp"], r["fn"], r["fixed"], r["broken"], r["net"],
                 f'{r["difficult"]}/533', r["difficult_tp"]]
        return "<tr>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>"
    tbody = "".join(result(r) for r in runs)
    images = ""
    for key, title in (("ai-decisions","Compare joined and skipped channels"), ("model","How SecureBERT contributes to a score")):
        raw = (folder / "demo" / (key + ".png")).read_bytes()
        images += f'<details><summary>{title}</summary><img alt="{title}" src="data:image/png;base64,{base64.b64encode(raw).decode()}"></details>'
    verdict = "A candidate passed the validation gates. Independent evaluation is still required." if any(r["passed"] for r in runs[1:]) else "No new run met the target."
    report = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RedTraces • Analyst briefing</title><style>
*{{box-sizing:border-box}}body{{color:#f6f7fb;background:#0c1017;font:16px/1.55 system-ui;margin:0}}
main{{max-width:1240px;margin:auto;padding:5vw 4vw}}h1{{font:650 clamp(34px,5vw,68px)/1.05 system-ui;letter-spacing:-.05em;margin:.45em 0}}
header,small{{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#a9b5cb}}header b{{color:#ff8392}}h2{{margin:42px 0 10px;letter-spacing:-.035em}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px}}article,details,li,div{{background:#141b25;border:1px solid #293444;border-radius:14px}}
article,details,li{{padding:16px}}strong{{display:block;font-size:32px}}p{{color:#bcc6d6;max-width:84ch}}details{{margin:12px 0}}summary{{cursor:pointer}}img{{max-width:100%;margin-top:14px}}ul{{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(245px,1fr));gap:8px}}li b{{float:right}}
a,summary,b{{color:#89e5c7}}div{{overflow:auto;max-height:540px}}table{{border-collapse:collapse;width:100%;white-space:nowrap;text-align:right;font-size:14px;font-variant-numeric:tabular-nums}}
th,td{{padding:13px;border-bottom:1px solid #293444}}th{{position:sticky;top:0;background:#253044}}td:first-child,th:first-child{{text-align:left}}tbody tr:first-child{{color:#89e5c7}}tr:hover{{background:#243043}}
</style><main><header><b>RedTraces</b> &nbsp; / &nbsp; Analyst briefing &nbsp; / &nbsp; Social v14.1</header>
<h1>From Telegram to triage</h1><p>Local snapshot · {html.escape(summary["count_utc"][:19].replace("T"," "))} UTC</p><section>{cards}</section>
<p>{summary["configured"]} public handles were configured. {summary["unavailable"]} were unavailable at review. New joins are included in verified memberships. Post counts combine {summary["database"]:,} database keys and {summary["history"]:,} history keys with {summary["overlap"]:,} overlaps removed. Forwarded text can appear under multiple keys.</p>
{images}<h2>Public IP evidence</h2><ul>{provider}</ul>
<p>Latest conclusive report per provider and IP within the last 100 saved lookups. OTX pulse mentions and network routes supply context. Spamhaus DROP matches use a downloaded feed. Missing reports cannot establish safety.</p>
<h2>What changed in validation</h2>
<p>All 2,215 labels stayed fixed. Each run covered 100% of the reused validation set. The reference got <b>1,924 correct</b>. The target requires 1,994 correct and at least 886 true positives. {verdict}</p>
<p>The refreshed index retained {data['screened']['news_retained']:,} Telegram posts and {data['screened']['templates_retained']:,} synthetic records. Synthetic messages reduce to seven template votes. The two fitted models used 4,438 approved training labels. Only 533 difficult decisions could change. This experiment does not estimate accuracy on live Telegram traffic.</p>
<div tabindex="0"><table><thead><tr>{''.join('<th>'+h+'</th>' for h in ['Experiment','Accuracy','Precision','Recall','F1','FP','FN','Fixed','Broken','Net','Difficult','Difficult TP'])}</tr></thead><tbody>{tbody}</tbody></table></div>
<p>The deployed Social v4 ensemble remains unchanged. The dashboard includes earlier results and live source status.</p></main></html>"""
    (dest / "RedTraces-Analyst.html").write_text(report, encoding="utf-8")
    print("Verified runs", len(runs), "posts", summary["telegram"], "new joins", summary["joined"])
    print(summary["providers"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    export(parser.parse_args().folder)
