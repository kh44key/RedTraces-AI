from playwright.sync_api import sync_playwright
from pathlib import Path
import sys
assert sys.argv[1].isdigit()
with sync_playwright() as p:
 br=p.chromium.launch(headless=True,executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",args=["--enable-unsafe-swiftshader"])
 pg=br.new_page(viewport={'width':1440,'height':920},device_scale_factor=1)
 errors=[]
 def record_error(e):
  # Record source locations without displaying posts or live record values.
  import re
  frames=re.findall(r'([A-Za-z0-9_-]+\.js:\d+:\d+)',e.stack or '')[:6]
  errors.append((e.name,frames))
  print("Browser exception",e.name,frames,flush=True)
 pg.on('pageerror',record_error)
 pg.goto('http://localhost:'+sys.argv[1]+'/',wait_until='domcontentloaded')
 try:pg.wait_for_selector('.rt-view',timeout=16000)
 except:print('Missing view')
 pg.set_default_timeout(14000)
 pg.wait_for_timeout(1500)
 try:pg.wait_for_selector('.rt-refresh:not([disabled])',timeout=55000)
 except:print("loading timeout")
 pg.wait_for_timeout(900)
 print("JS status",pg.evaluate("document.querySelector('.rt-stat strong')?.textContent"),pg.locator('.rt-main').get_by_text('Some services are unavailable',exact=False).count())
 assert pg.locator('.si-orbit b').inner_text()=='111,559'
 pg.get_by_role("button",name="Direct collection",exact=True).click()
 assert "Reddit" in pg.locator('.si-breakdown').inner_text()
 assert pg.locator('.si-progress').count()==0
 legend=pg.locator('.rt-legend').first
 legend.get_by_text('Auto-discovery',exact=True).first.wait_for(timeout=30000)
 assert 'Auto-discovery' in legend.locator('> div').last.inner_text()
 displayed=legend.locator('> div').filter(has_text='Telegram').locator('b').inner_text()
 assert int(displayed.replace(',',''))>1000 and displayed in pg.locator('.si-breakdown').inner_text()
 print("Telegram platform counts agree",displayed)
 pg.get_by_role("button",name="Publisher feeds",exact=True).click()
 assert "Bluesky" in pg.locator('.si-breakdown').inner_text()
 pg.get_by_role("button",name="Try example").click()
 pg.get_by_role("button",name="Analyze post",exact=False).click()
 pg.locator('.si-ai output').filter(has_text='CTI relevant').wait_for(timeout=26000)
 assert 'Threshold 0.53' in pg.locator('.si-ai output').inner_text()
 pg.get_by_role("button",name="Routine example",exact=True).click()
 pg.locator('.si-tools button').first.click()
 pg.locator('.si-ai output').filter(has_text='Low relevance').wait_for(timeout=26000)
 assert pg.locator('.si-metric').count()==0
 assert '84.94%' not in pg.locator('.si-ai').inner_text()
 assert '2,550 test records' not in pg.locator('.si-ai').inner_text()
 print('Local AI positive and negative decisions verified')

 pg.emulate_media(reduced_motion="reduce")
 pg.wait_for_timeout(250)
 nav=pg.locator('nav[aria-label="Main navigation"] button')
 print('Tabs',nav.count())
 for i in range(1,nav.count()):
  try:
   nav.nth(i).click()
   pg.wait_for_selector('.rt-view')
   pg.wait_for_timeout(450)
   tab=pg.locator('main').get_attribute('data-view')
   if tab in ('autodiscovery','telegram','darkweb','forums'):
    pg.wait_for_selector('.rt-refresh:not([disabled])',timeout=55000)
    pg.wait_for_timeout(250)
   if i==1:
    pg.locator('.ax-seg button').nth(1).click()
    assert pg.locator('.ax-scroll').nth(1).locator('tbody tr').count()==11
    pg.locator('.ax-seg button').nth(2).click()
    assert pg.locator('.ax-scroll').nth(1).locator('tbody tr').count()==10
    pg.locator('.ax-seg button').nth(0).click()
    pg.locator('.ax-seg button').nth(3).click()
    pg.locator('.ax-seg button').nth(1).click()
    pg.locator('.ax-filename').first.click()
    box=pg.locator('dialog.ax-dialog')
    box.locator('tbody tr').first.wait_for()
    assert box.locator('tbody tr').count()==40
    box.locator('.ax-pages button').last.click()
    assert box.locator('tbody td').first.inner_text()=='41'
    box.locator('input').fill('ID-')
    assert box.locator('tbody tr').count()==40
    pg.keyboard.press('Escape')
    box.wait_for(state="hidden")
    pg.locator('.ax-seg button').nth(2).click()
    pg.locator('.ax-filename').nth(1).click()
    box.locator('tbody tr').first.wait_for()
    box.get_by_text('CISA KEV only').click()
    assert box.locator('tbody tr').count()>0
    assert box.locator('tbody tr').first.locator('td').last.inner_text()=='Yes'
    box.get_by_text('Close ×').click()
    pg.locator('.ax-seg button').first.click()
    pg.get_by_text('SHA-256',exact=True).first.click()
    assert len(pg.locator('.ax-hash').inner_text())==64
    pg.locator('.ax-series button').nth(5).focus()
    assert pg.locator('.ax-series button').nth(5).get_attribute('aria-pressed')=='true'
    pg.evaluate('window.scrollTo(0,0)')
   if i in (1,2):
    with pg.expect_download() as download:
     pg.locator('.ax-titlebar button').first.click()
    import json
    raw=Path(download.value.path()).read_text()
    assert 't.me/+' not in raw and 'REDTRACES_' not in raw
    snap=json.loads(raw)
    if i==1:
     assert len(snap['sheets'])==21
     latest=snap['latestTelegram']
     assert latest['database']+latest['history']-latest['overlap']==latest['telegram']
    else:
     assert len(snap['results'])==80
     assert sum(r['name'].startswith('v14.1 ') for r in snap['results'])==15
     assert sum(r['name'].startswith('v14 ') for r in snap['results'])==7
     assert sum(r['name'].startswith('v13 ') for r in snap['results'])==18
     assert sum(r['name'].startswith('v12 ') for r in snap['results'])==10
     assert sum(r['name'].startswith('v11 ') for r in snap['results'])==9
     assert all(r['n']==2215 and r['coverage']==1 for r in snap['results'])
    print('export verified',i)
   if tab=='qualification':
    cards=pg.locator('[data-assessment="ai"]')
    cards.first.wait_for(timeout=25000)
    assert pg.get_by_label("Approved public handle").is_visible()
    if Path("outputs/dashboard-static/telegram-review.json").exists():
     pg.get_by_label("Channel review totals").wait_for()
     assert str(json.loads(Path("outputs/dashboard-static/telegram-review.json").read_text())["capacity"]) in pg.locator('.cr-stats').inner_text()
     pg.get_by_label('Presentation mode').check()
     assert pg.get_by_label('Approved public handle').count()==0
     assert '@' not in pg.locator('.rt-live-qualification').inner_text()
     pg.get_by_label('Assessment filter').select_option(label='New joins')
     if cards.count():
      assert 'Verified member' in cards.first.inner_text()
      cards.first.get_by_text('Show AI decisions').click()
      evidence=cards.first.locator('.cr-scroll tbody tr')
      assert 5<=evidence.count()<=20
      assert evidence.filter(has_text='Pass').count()>=3
      print('New join and per-post evidence verified',evidence.count())
     pg.get_by_label('Assessment filter').select_option(label='Verified members')
    verified=cards.filter(has_text="Verified member").count()
    assert verified>=2
    print('Verified memberships displayed',verified)
   if tab=='tracing':
    buttons=pg.get_by_role("button",name="Inspect forwarded post",exact=True)
    buttons.first.wait_for(timeout=25000)
    total,hidden,visible,other=[int(x.replace(',','')) for x in pg.locator('.ev-kpis b').all_inner_texts()]
    assert total==hidden+visible+other and visible==buttons.count() and visible>0
    origin=pg.locator('.rt-connection-card h3').first.inner_text()
    buttons.first.click()
    pg.get_by_role("dialog").get_by_text(origin,exact=True).wait_for()
    pg.keyboard.press("Escape")
    pg.get_by_role("dialog").wait_for(state="hidden")
    print('Forward detail verified, total / hidden / visible / other',total,hidden,visible,other)
   if tab=='darkweb' and Path('outputs/dashboard-static/darkweb-summary.json').exists():
    import json
    summary=json.loads(Path('outputs/dashboard-static/darkweb-summary.json').read_text())
    panel=pg.locator('.rt-bulletins')
    panel.wait_for()
    assert [int(x) for x in panel.locator('.ev-kpis b').all_inner_texts()]==[summary[k] for k in ('sources','pages','added','stored')]
    assert all(topic['name'] in panel.inner_text() for topic in summary['topics'])
    print('Isolated module counts verified',summary['stored'])
   if tab=='telegram':
    search=pg.get_by_role('searchbox',name='Find a security keyword')
    search.fill('NADRA')
    assert 'NADRA' in pg.locator('.si-tags').inner_text()
    search.fill('')
    pg.locator('.si-topics button').click()
    assert pg.locator('.si-tags span').count()>=100
   if tab in ('signals','iocs','reddit','autodiscovery'):
    assert pg.locator('.ax-pages').first.is_visible()
    pg.locator('.ax-pages button').nth(1).click()
    assert pg.locator('.ax-pages span').first.inner_text().startswith('61')
   if tab in ('telegram','autodiscovery','facebook','instagram','twitter','reddit'):print('filtered rows',pg.locator('.ax-ribbon b').first.inner_text())
   print(i,pg.locator('main').get_attribute('data-view'),pg.evaluate("document.querySelector('.rt-view').innerText.length"),pg.evaluate("document.documentElement.scrollWidth"),pg.locator('.ax-ribbon').count())
   assert pg.evaluate("document.documentElement.scrollWidth")<=1440
  except Exception as e:print('failed',i,type(e).__name__,e.__traceback__.tb_lineno);raise RuntimeError('Check failed on tab '+str(i)) from None
 nav.nth(0).click()
 pg.set_viewport_size(dict(width=390,height=844))
 pg.wait_for_timeout(800)
 print(pg.title(),pg.locator('.rt-view').count(),pg.evaluate('document.documentElement.scrollWidth'))

 pg.locator('.rt-mobile-menu').click()
 pg.locator('.ax-select').click()
 pg.locator('.ax-options button').nth(1).click()
 assert pg.locator('main').get_attribute('data-view')=='library'
 pg.wait_for_timeout(450)
 assert pg.evaluate('document.documentElement.scrollWidth')==390
 assert not pg.locator('.rt-sidebar').is_visible()
 print('Mobile navigation OK')
 assert not errors,errors
 br.close()
