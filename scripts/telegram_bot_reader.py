"""Opt-in reader for a dedicated admin-added Telegram Bot API bot. Never joins or sends messages."""
from datetime import datetime, timezone
from pathlib import Path
import argparse, hashlib, re, sqlite3, time
import requests
from atlas_snapshot import channel_list
from public_broadcasts import PATTERNS
from security_topics import topic as classify_topic
from telegram_history import clean, store

def record(update,allowed):
    # Ignore private conversations, profiles, media, forwarded payloads and group chats.
    post=update.get('channel_post') or {}
    chat=post.get('chat') or {}
    handle=str(chat.get('username') or '').lower()
    key=post.get('message_id')
    if chat.get('type')!='channel' or handle not in allowed or type(key)!=int or key<1:
        return None
    if post.get('has_protected_content') or post.get('forward_origin'):return None
    text=clean(post.get('text') or '')
    topic=classify_topic(text,PATTERNS)
    if not topic or not isinstance(post.get('date'),int):return None
    digest=hashlib.md5((handle+'/'+str(key)).encode('ascii')).hexdigest()
    day=datetime.fromtimestamp(post['date'],timezone.utc).date().isoformat()
    return digest,day,topic,text,datetime.now(timezone.utc).isoformat()

def run(database):
    file=Path('private/telegram-bot/.env')
    if not file.is_file():return 'Missing dedicated bot configuration.'
    match=re.search(r'(?m)^TELEGRAM_BOT_TOKEN\s*=\s*([0-9]{6,12}:[\w-]{30,60})[ \t]*$',file.read_text(encoding='utf-8-sig'))
    if not match:return 'Bot not configured. No API request made.'
    session=requests.Session()
    session.trust_env=False
    def get(method,**params):
        response=session.post('https://api.telegram.org/bot'+match[1]+'/'+method,
                              json=params,timeout=(10,45),allow_redirects=False)
        if response.status_code!=200 or not response.json().get('ok'):
            raise RuntimeError('Service unavailable')
        return response.json()['result']
    # This reader is for a new, dedicated bot. Never remove or replace an existing webhook.
    if get('getWebhookInfo').get('url'):return 'Webhook present. Polling refused.'
    who=get('getMe')
    if not who.get('is_bot'):return 'A dedicated bot account is required.'
    cursor='bot:'+hashlib.sha256(str(who['id']).encode()).hexdigest()
    with sqlite3.connect(database,timeout=15) as db:
        store(db)
        saved=db.execute('select v from control where k=?',(cursor,)).fetchone()
        offset=int(saved[0]) if saved else 0
        while True:
            handles=set(channel_list(Path('.env'))[0])
            if not handles:return 'No approved public handles.'
            updates=get('getUpdates',offset=offset,allowed_updates=['channel_post'],timeout=30,limit=50)
            with db:
                for update in updates:
                    data=record(update,handles)
                    if data:db.execute('insert or ignore into posts values(?,?,?,?,?)',data)
                    offset=max(offset,update['update_id']+1)
                db.execute('insert or replace into control values(?,?)',(cursor,offset))
            time.sleep(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database',type=Path)
    args=parser.parse_args()
    try:print(run(args.database))
    except (requests.RequestException,ValueError,RuntimeError,KeyError,sqlite3.Error,OSError):
        raise SystemExit('Polling stopped. Check the dedicated bot, local storage and platform cooldown before retrying.') from None
