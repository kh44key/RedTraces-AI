"""Read-only local RedTraces audit. Output aggregate counts, never posts or logins."""
import argparse
import csv
import hashlib
import html
import json
import re
import sqlite3
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, timeout=60, encoding="utf-8").strip()


def db(service, *args):
    return command("docker", "compose", "exec", "-T", service, *args)


def mysql(sql):
    return db("mysql", "sh", "-c", 'MYSQL_PWD="$MYSQL_PASSWORD" mysql -upkcert -N -B -e "$1"',
              "social-audit", sql).splitlines()


def pg(sql):
    return db("redtraces-postgres", "psql", "-XAt", "-U", "redtraces", "-d", "redtracesai",
              "-c", sql).splitlines()


def audit(since):
    old = set(pg("""SELECT DISTINCT md5(lower(split_part(url,'/',4))||'/'||(metadata->>'message_id'))
        FROM collected_messages WHERE platform='telegram' AND url ~* '^https?://t.me/[a-z_0-9]+/[0-9]+'
        AND metadata->>'message_id'=split_part(url,'/',5) AND NOT (metadata ? 'provider')
        AND length(trim(raw_text))>0"""))
    recent = {}
    for row in mysql("""SELECT md5(concat(lower(trim(leading '@' from channel)),'/',message_id)),
            min(left(replace(processed_at,'T',' '),19)) FROM telegram_leaks_db.leaks
            WHERE length(trim(text))>0 AND channel IS NOT NULL AND message_id IS NOT NULL GROUP BY 1"""):
        key, stamp = row.split('\t')
        recent[key] = stamp
    counts = dict(telegram=len(old | recent.keys()))
    added = dict(telegram=sum(d >= since and k not in old for k,d in recent.items()))
    overlap = len(old & recent.keys())
    counts['reddit'], added['reddit'] = map(int, pg(f"""
        SELECT count(*),count(*) filter(where first_seen >= '{since}+00'::timestamptz)
        FROM (SELECT metadata->>'content_kind',metadata->>'reddit_id',min(collected_at) first_seen
        FROM collected_messages WHERE platform='reddit' AND NOT (metadata ? 'provider')
        AND metadata ? 'reddit_id' AND length(trim(raw_text))>0 GROUP BY 1,2) AS direct""")[0].split('|'))
    excluded = {}
    for name, table, column in (
        ("facebook", "facebook_leaks_db.fb_leaks", "post_id"),
        ("instagram", "instagram_leaks_db.ig_leaks", "post_id"),
        ("x", "x_leaks_db.x_leaks", "tweet_id")
    ):
        query = f"""SELECT count(*),coalesce(sum(first_seen >= '{since}'),0) FROM (
            SELECT {column},min(left(replace(processed_at,'T',' '),19)) first_seen FROM {table}
            WHERE coalesce(author_id,'') <> 'serper-public-index' AND LEFT({column},7)<>'serper_'
            AND length(trim(text))>0 GROUP BY {column}) t"""
        counts[name], added[name] = map(int,mysql(query)[0].split('\t'))
        excluded[name] = int(mysql(f"SELECT count(*) FROM {table} WHERE author_id='serper-public-index' OR LEFT({column},7)='serper_'")[0])
    dark = pg(f"""SELECT count(*),count(*) FILTER(WHERE collected_at>='{since}+00'::timestamptz),
                  count(distinct metadata->>'content_reference_sha256')
                      FILTER(WHERE collected_at>='{since}+00'::timestamptz AND author IS NULL AND url IS NULL
                      AND metadata->>'retention_policy'='metadata_only')
                  FROM collected_messages WHERE platform='darkweb'""")[0].split('|')
    activity = {}
    for row in mysql(f"""SELECT lower(w.handle),count(l.id),
            coalesce(sum(left(replace(l.processed_at,'T',' '),19)>='{since}'),0)
            FROM telegram_leaks_db.watched_channels w LEFT JOIN telegram_leaks_db.leaks l
            ON lower(l.channel)=lower(w.handle) WHERE w.handle regexp '^[a-zA-Z0-9_]{{5,32}}$'
            GROUP BY lower(w.handle) ORDER BY 3 DESC,1"""):
        handle,total,delta = row.split('\t')
        activity[handle] = dict(mysql_rows=int(total),new=int(delta))
    empty = int(pg("""SELECT count(*) FROM collected_messages WHERE platform='telegram'
                      AND coalesce(length(trim(raw_text)),0)=0""")[0])
    tg_text = mysql(f"""SELECT count(distinct md5(trim(text))) from telegram_leaks_db.leaks
        where left(replace(processed_at,'T',' '),19)>='{since}' and length(trim(text))>0""")
    discovery = int(pg(f"""SELECT count(*) FROM collected_messages WHERE platform='autodiscovery'
                       AND collected_at>='{since}+00'::timestamptz""")[0])
    return dict(checked_utc=datetime.now(timezone.utc).isoformat(), since_utc=since, by_platform=counts,
                inserted_by_platform=added, posts_and_comments=sum(counts.values()), new=sum(added.values()),
                remaining_to_100000=max(0,100000-sum(counts.values())),telegram_mysql=len(recent),
                telegram_postgres=len(old), telegram_overlap=overlap,
                monitored_channels=int(mysql("SELECT COUNT(*) FROM telegram_leaks_db.watched_channels")[0]),
                telegram_channels=activity,new_telegram_distinct_text_in_mysql=int(tg_text[0]),
                excluded_blank_telegram=empty,autodiscovery_insertions=discovery,
                excluded_public_index_mysql=excluded, darkweb_separate=dict(records=int(dark[0]),new=int(dark[1]),
                    new_distinct_metadata_only=int(dark[2])),
                basis="Direct channel and post IDs, including Reddit submissions and comments. Excludes search providers, autodiscovery, dark web and archives. Distinct posts can repeat text. MySQL collection timestamps assumed UTC.")


def references(directory):
    topic_files = {"data_breaches":"190b0e14b291f86e1670247eb4d6d0d8c95b0d40",
                   "log4j":"e4f97e30ffce8a3c3db00934e0a3b7f043a616da"}
    sets = {}
    for topic,digest in topic_files.items():
        raw = (directory / f"ids_twitter_{topic}.txt").read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest() != digest:
            raise ValueError(f"Unverified source file for {topic}")
        values = [v.strip() for v in raw.decode("ascii").splitlines() if v.strip()]
        if not all(re.fullmatch(r"[1-9][0-9]{10,19}", v) for v in values):
            raise ValueError("Invalid reference format")
        sets[topic] = set(values)
    with sqlite3.connect(directory / "x_public_references.sqlite3") as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS refs (post_id TEXT PRIMARY KEY, data_breaches INTEGER, log4j INTEGER)")
        ids = sets["data_breaches"] | sets["log4j"]
        conn.executemany("INSERT OR REPLACE INTO refs VALUES (?,?,?)",
                         ((v,v in sets["data_breaches"],v in sets["log4j"]) for v in sorted(ids)))
        conn.commit()
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("Reference integrity check failed")
    return dict(source="https://github.com/PEASEC/cybersecurity_dataset/tree/6d6294e101606e6f17a4c6413597f620281983b5/sources",
                kind="Historical post identifiers only. No post text, no verification that posts still exist. Not included in direct counts.",
                file_counts={k:len(v) for k,v in sets.items()}, unique_references=len(ids),
                in_both_files=len(sets["data_breaches"] & sets["log4j"]))


def extra_posts(directory):
    with sqlite3.connect((directory / "publisher_posts.sqlite3").resolve().as_uri() + "?mode=ro",uri=True) as db:
        db.execute("BEGIN")
        n,bodies = db.execute("SELECT COUNT(DISTINCT uri),COUNT(DISTINCT body) FROM posts").fetchone()
        feeds = dict(db.execute("SELECT handle,count(*) FROM posts GROUP BY handle ORDER BY 2 DESC"))
        done = db.execute("SELECT sum(complete) FROM progress").fetchone()[0]
        if n!=sum(feeds.values()) or db.execute("PRAGMA quick_check").fetchone()[0]!="ok":
            raise RuntimeError("Bluesky verification failed")
    db.close()
    return dict(posts=n,distinct_cleaned_text=bodies,completed_feeds=done,publishers=feeds,
                basis="Supplemental public publisher posts. Keyword-matched. No search service, replies, reposts or linked-page downloads. Not human threat labels.")


def report(out, stats):
    blue = stats.get("bluesky_separate",{})
    refs = stats.get("x_research_archive",{})
    dark = stats["darkweb_separate"]
    def table(labels, rows):
        head = "".join("<th>"+html.escape(s)+"</th>" for s in labels)
        body = "".join("<tr>"+"".join("<td>"+html.escape(f"{s:,}" if isinstance(s,int) else str(s))+"</td>"
                                        for s in row)+"</tr>" for row in rows)
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    main = table(["Direct source","Unique records","Added"],[(k, v,stats["inserted_by_platform"][k])
                 for k,v in stats["by_platform"].items()])
    channels = table(["Public channel","Stored in MySQL","Added"],[(k,v["mysql_rows"],v["new"])
                     for k,v in stats["telegram_channels"].items()])
    extra = table(["Public publisher","Bluesky posts"], list(blue.get("publishers",{}).items()))
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>RedTraces · Social collection</title>
<style>
body{{background:#f3f5f7;color:#132237;margin:0;font:16px/1.5 system-ui}}main{{max-width:970px;margin:auto;padding:28px 4%}}
header,section{{border-radius:16px;background:white;padding:22px;margin-bottom:16px}}header{{background:#102039;color:white}}
h1,h2,p{{margin:0 0 12px}}h1{{font-size:clamp(23px,4vw,36px)}}h2{{font-size:20px}}small{{color:#9df4dd}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}td,th{{text-align:right;padding:8px 3px;border-bottom:1px solid #e6eaef}}
td:first-child,th:first-child{{text-align:left;overflow-wrap:anywhere}}th{{font-size:13px;color:#427164}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(345px,100%),1fr));gap:16px}}
progress{{width:100%;height:13px;accent-color:#36c3a1}}a{{color:#006958}}summary{{cursor:pointer;font-weight:650}}
</style><main><header><small>REDTRACES &nbsp; / &nbsp; SNAPSHOT &nbsp; {stats["checked_utc"][:19].replace("T"," ")} UTC</small>
<h1>{stats["posts_and_comments"]:,} direct records across five requested platforms</h1>
<progress value="{stats["posts_and_comments"]}" max="100000"></progress>
<p>{stats["new"]:,} new since {stats["since_utc"]} UTC · {stats["remaining_to_100000"]:,} remaining to 100,000</p>
Includes historical posts and comments. Counts use platform IDs and include repeated text. These are unlabelled observations.</header>
<div class="grid"><section><h2>Social records</h2>{main}
<p>Telegram includes {stats["telegram_mysql"]:,} MySQL and {stats["telegram_postgres"]:,} PostgreSQL records with {stats["telegram_overlap"]} overlapping IDs.
New Telegram records contained {stats["new_telegram_distinct_text_in_mysql"]:,} distinct trimmed texts.</p>
<p>Excluded {stats["excluded_blank_telegram"]} blank Telegram rows and all search results. Autodiscovery inserted {stats["autodiscovery_insertions"]} rows during this window.</p>
<p>Collection times assume UTC for MySQL. Counts are separate from training and scoring.</p></section>
<section><h2>Additional public social posts</h2><p>{blue.get("posts",0):,} Bluesky posts · {blue.get("distinct_cleaned_text",0):,} distinct cleaned texts · {blue.get("completed_feeds",0)} completed feeds.</p>
<p>Including Bluesky gives {stats.get("all_direct_social_including_bluesky",stats["posts_and_comments"]):,} social records. Publisher posts passed a keyword filter. They are stored separately.</p>
<details><summary>Publisher breakdown</summary>{extra}</details><hr>
<h2>Excluded from the social total</h2><p>Dark web · {dark["new"]:,} new metadata rows, {dark["records"]:,} historical and new combined.</p>
<p>X research archive · {refs.get("unique_references",0):,} unique identifiers only. No post text. <a href="https://github.com/PEASEC/cybersecurity_dataset">PEASEC dataset</a></p></section></div>
<section><h2>Telegram · {stats["monitored_channels"]} monitored channels</h2>{channels}</section>
</main></html>"""
    (out/"social_report.html").write_text(page,encoding="utf-8")
    with zipfile.ZipFile(out/"RedTraces-social-audit.zip","w",zipfile.ZIP_DEFLATED) as z:
        for item in ["social_report.html","direct_counts.json","direct_counts.csv","telegram_channels.csv"]:
            z.write(out/item,item)
    with zipfile.ZipFile(out/"RedTraces-social-audit.zip") as z:
        if z.testzip() is not None:
            raise RuntimeError("Report verification failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since",required=True,help="UTC run start, e.g. 2026-12-26T10:24:57")
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--index-references",action="store_true")
    args = parser.parse_args()
    since = datetime.strptime(args.since,"%Y-%m-%dT%H:%M:%S").isoformat(" ")
    args.output.mkdir(parents=True,exist_ok=True)
    result = audit(since)
    if args.index_references:
        result["x_research_archive"] = references(args.output)
    if (args.output/"publisher_posts.sqlite3").exists():
        extra = extra_posts(args.output)
        total = result["posts_and_comments"] + extra["posts"]
        result.update(bluesky_separate=extra,all_direct_social_including_bluesky=total,
                      remaining_including_bluesky=max(0,100000-total))
    data = json.dumps(result,indent=2)
    (args.output/"direct_counts.json").write_text(data+"\n",encoding="utf-8")
    with (args.output/"direct_counts.csv").open("w",encoding="utf-8",newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["platform","direct_unique_records","new_since_start_utc"])
        for key,value in result["by_platform"].items():
            writer.writerow([key,value,result["inserted_by_platform"][key]])
    with (args.output/"telegram_channels.csv").open("w",encoding="utf-8",newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["public_channel","local_mysql_posts","new_local_posts_since_start_utc"])
        for handle,row in result["telegram_channels"].items():
            writer.writerow([handle,row["mysql_rows"],row["new"]])
    report(args.output,result)
    print(data)
