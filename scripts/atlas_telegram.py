"""Check the local Telegram worker and refresh only user-listed, already monitored public broadcasts.
The collector enforces eligibility and stops at its existing account and channel limits.
Never print, export or submit private invitations or raw messages.
"""
import argparse,json,time,urllib.error,urllib.request
from pathlib import Path
from atlas_snapshot import channel_list

def local(route, body=None):
    url='http://127.0.0.1:8101/'+route
    req=urllib.request.Request(url,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=175) as r:
        return json.load(r)

def run(refresh=False):
    public,stats=channel_list(Path('.env'))
    state={**stats,'attempts':0,'qualified':0,'reported_imports':0,'monitored':0,'overlap':0,'status':'offline'}
    try:
        tracked={(row['handle'] or '').lower().lstrip('@') for row in local('channels')}
        eligible=[h for h in public if h in tracked]
        state.update(monitored=len(tracked),overlap=len(eligible))
        accounts=local('accounts')
        if not any(a['status']=='online' and a.get('active') for a in accounts):
            state['status']='connecting' if any(a['status']=='connecting' for a in accounts) else 'offline'
            return state
        state['status']='online'
        if refresh:
            for handle in eligible:
                state['attempts']+=1
                result=local('qualify-channel',{'handle':handle,'join_if_relevant':True})
                state['qualified']+=int(result['state'] in ('Qualified','Monitoring'))
                state['reported_imports']+=int(result['imported'])
                time.sleep(3)
    except urllib.error.HTTPError as err:
        state.update(status='paused',http_code=err.code)
    except (OSError,ValueError,TypeError,KeyError):
        state['status']='unavailable'
    return state

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh',action='store_true')
    print(json.dumps(run(parser.parse_args().refresh)))
