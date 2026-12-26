from pathlib import Path
from playwright.sync_api import sync_playwright
import json
import runpy
from datetime import datetime, timezone
from check_desk import check as check_desk
root=Path('src/aitrader/web/static')
compact=json.loads(Path('research/shadow-book/compact.json').read_text())
archive=Path('research/shadow-book/archive.json')
full=json.loads((archive if archive.exists() else archive.with_name('state.json')).read_text())
project=runpy.run_path('research/shadow-book/compact.py')['public_view']
visible=project(full)
assert visible["strategies"] == full["strategies"]
assert compact["coverage"] == full["coverage"]
assert any(row.get("terminal") for row in full["strategies"])
state=json.dumps(visible)
validation=json.loads(Path('src/aitrader/data/stage2-validation.json').read_text())
exam_validation=json.loads(Path('src/aitrader/data/stage3-validation.json').read_text())
shadow_pilot=json.loads(Path('src/aitrader/data/stage4-pilot.json').read_text())
shadow_forward=json.loads(Path('research/stage4/forward-v1.json').read_text())
now=datetime.now(timezone.utc).isoformat()
ov={"bot_up":True,"entries_paused":False,"kill_switch":None,"company":{"demo":{"closed_pnl":-137.34,"open_pnl":12.34,"closed":27,"wins":11,"pf":.76,"open_positions":1,"since":"2026-12-13T00:00:00Z"},"rows":[],"tested":0,"roster_confirmed":True},"demo_book":{"strategies":11,"pairs":11,"open_positions":1,"rows":[{"coin":"MNT","pair":"MNT/USDT:USDT","id":"mnt","method":"MACD + ADX","timeframe":"2h","status":"active","admits_entry":True}]},"open_trades":[],"equity":[]}
audit={"ts":now,"trades":{"1":{"id":1,"pair":"MNT/USDT:USDT","strategy":"MNT-MACD","side":"long","outcome":"loss","pnl":-12.34,"reason":"stop_loss","close":now,"open":now,"manual":False,"data_complete":True,"entry_signal_status":"matched","entry_match_version":2,"exit_fills":2,"initial_r":-1.1,"regime":"bear"},"2":{"id":2,"pair":"BNB/USDT:USDT","strategy":"BNB-MACD","side":"short","outcome":"win","pnl":20.25,"reason":"roi","close":now,"open":now,"manual":False},"3":{"id":3,"pair":"MNT/USDT:USDT","strategy":"manual-123","side":"long","outcome":"loss","pnl":-1,"manual":True,"close":now}}}
signals={"version":2,"ts":now,"coverage":{"expected":2,"exchange":1,"fallback":1,"unavailable":0},
 "coverage_rows":[{"pair":"MNT/USDT:USDT","strategy":"MNT-MACD","source":"exchange"}],
 "rows":[{"key":"m","pair":"MNT/USDT:USDT","tag":"MNT-MACD","side":"long","close":now,"entry":now,"trade_id":1,"source":"exchange","v":"taken","delay_s":5},
 {"key":"b","pair":"BNB/USDT:USDT","tag":"BNB-MACD","side":"short","close":now,"source":"bot","v":"unknown","why":"fallback_candles"}]}
with sync_playwright() as p:
 browser=p.chromium.launch(args=['--no-sandbox'])
 for width in (375,390,430,1440):
  context=browser.new_context(viewport={"width":width,"height":844},is_mobile=width<700,has_touch=width<700)
  page=context.new_page(); errs=[]; requests=[]
  page.on('pageerror',lambda e:errs.append(e.stack or str(e)))
  def route(r):
   url=r.request.url;requests.append(url)
   if url.startswith('http://demo.test/static/'):
    f=root/url.split('/static/')[1].split('?')[0]
    if f.exists():return r.fulfill(path=str(f),content_type='text/javascript' if f.suffix=='.js' else 'text/css')
   if url=='http://demo.test/':return r.fulfill(path=str(root/'control.html'),content_type='text/html')
   if url=='http://demo.test/control-lab':return r.fulfill(path=str(root/'control-lab.html'),content_type='text/html')
   if url.endswith('/api/control-lab/search-validation'):return r.fulfill(json=validation)
   if url.endswith('/api/control-lab/exam-validation'):return r.fulfill(json=exam_validation)
   if url.endswith('/api/control-lab/shadow-pilot'):return r.fulfill(json=shadow_pilot)
   if 'stage4/forward-v1.json' in url:return r.fulfill(json=shadow_forward,headers={'Access-Control-Allow-Origin':'*'})
   if '/api/control-lab/' in url:return r.fulfill(json={'available':False})
   if 'compact.json' in url:return r.fulfill(json=compact,headers={'Access-Control-Allow-Origin':'*'})
   if 'shadow-book/state.json' in url:return r.fulfill(body=state,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'})
   if '/api/overview' in url:return r.fulfill(json=ov)
   if '/api/trade-audit' in url:return r.fulfill(json=audit)
   if '/api/signal-audit' in url:return r.fulfill(json=signals)
   return r.fulfill(status=404,json={'error':'unavailable in fixture'},headers={'Access-Control-Allow-Origin':'*'})
  page.route('**/*',route)
  page.goto('http://demo.test/',wait_until='domcontentloaded')
  page.wait_for_timeout(3500)
  assert not any('shadow-book/state.json' in u for u in requests), 'heavy shadow download on home'
  assert 'Входы разрешены' in page.locator('#chRisk').inner_text()
  assert page.evaluate('document.documentElement.scrollWidth===innerWidth'), ('home overflow',width)
  if width<700:
   assert page.locator('#mobileOverview').is_visible()
   assert '137,34 USDT' in page.locator('#mobileOverview').inner_text()
   nav=page.locator('#tabs').bounding_box();assert nav['y']>700 and nav['y']+nav['height']<=845,nav
   assert page.locator('#tabs button').first.bounding_box()['height']>=44
   if width==390:page.screenshot(path='mobile-home.png')
   page.locator('[data-jump="tradeAudit"]').click()
  else:
   assert not page.locator('#mobileOverview').is_visible()
   page.locator('#tabs [data-t=overview]').click()
  page.locator('#auditRows .audit-row').first.wait_for(timeout=15000)
  page.locator('#shadowGlobalTable').wait_for(state='attached',timeout=20000)
  wallet=page.locator("#shadowCompact .shadow-wallets")
  wallet.get_by_role("heading",name="Отдельные кошельки · 100%").wait_for()
  assert "на стратегию" in wallet.inner_text()
  assert "расхождений:" in wallet.inner_text()
  solo=wallet.locator(":scope > .shadow-wallet-row").first
  if solo.count():
   solo.locator("summary").click()
   assert "Выигрышные сделки" in solo.inner_text() and "Убыточные сделки" in solo.inner_text()
   assert "PF закрытых" in solo.inner_text()
   solo.locator("summary").click()
  common=wallet.locator('[data-wallet-key="portfolio"]')
  if common.count():
   common.locator("summary").click()
   assert "кошелька на вход" in common.inner_text() and "Капитал на старте" in common.inner_text()
   assert page.evaluate('document.documentElement.scrollWidth===innerWidth'), ('wallet overflow',width)
  if width==390:
   wallet.scroll_into_view_if_needed()
   page.screenshot(path='mobile-shadow-wallets.png')
  assert page.locator('#auditRows .audit-row').count()==2
  page.locator('#auditQ').fill('MNT')
  page.locator('#auditOutcome').select_option('loss')
  assert page.locator('#auditRows .audit-row').count()==1
  page.locator('#auditRows summary').click()
  assert 'Совпадение ID, стороны и времени' in page.locator('#auditRows').inner_text()
  signal_section=page.locator('section:has(> #signalAudit)')
  if 'folded' in signal_section.get_attribute('class'):signal_section.locator('h2').click()
  page.locator('#saRows .audit-row').first.wait_for(timeout=15000)
  page.locator('#saQ').fill('BNB')
  page.locator('#saVerdict').select_option('unknown')
  assert page.locator('#saRows .audit-row').count()==1
  page.locator('#saRows summary').click()
  assert 'Только резервные свечи' in page.locator('#saRows').inner_text()
  assert page.evaluate('document.documentElement.scrollWidth===innerWidth'), ('overview overflow',width)
  if width==390:
   page.locator('#auditCard').scroll_into_view_if_needed()
   page.screenshot(path='mobile-audit.png')
  # Current recipes stay visible regardless of promotion eligibility.
  section=page.locator('section:has(> #sbook)')
  if 'folded' in section.get_attribute('class'):section.locator('h2').click()
  page.locator('.sb-q').fill('MNT')
  assert page.locator('.sb-mobile-row').count()>0
  page.locator('.sb-q').fill('AIOZ')
  assert page.locator('.sb-mobile-row').count()==0
  page.locator('#shadowGlobalTable').wait_for(state='attached')
  page.goto('http://demo.test/control-lab#search-validation',wait_until='domcontentloaded')
  reports=page.locator('#search-validation .search-result')
  reports.last.wait_for()
  assert reports.count()==3
  for item in reports.all():
   item.locator('summary').click()
   assert item.locator('.search-track').count()==6 and item.locator('.search-graph').is_visible()
  assert 'Кандидатов на продолжении' in reports.last.inner_text()
  assert page.evaluate('document.documentElement.scrollWidth===innerWidth'), ('lab results overflow',width)
  exam_items=page.locator('#exam-validation .search-result')
  exam_items.last.wait_for()
  assert exam_items.count()==len(exam_validation['groups'])
  for item in exam_items.all():
   item.locator('summary').click()
   assert item.locator('table').is_visible()
  assert page.evaluate('document.documentElement.scrollWidth===innerWidth'), ('exam results overflow',width)
  page.get_by_text('Данные тени по',exact=False).wait_for()
  assert 'Запись форварда недоступна' not in page.locator('#shadow-forward').inner_text()
  page.locator('#shadow-pilot > summary').click()
  page.locator('#shadow-pilot .lab-rows').first.wait_for()
  assert page.locator('#shadow-pilot .lab-rows').first.locator('tbody tr').count()==6
  page.locator('#shadow-pilot-results details > summary').first.click()
  assert page.locator('#shadow-pilot canvas').is_visible()
  assert page.evaluate('document.documentElement.scrollWidth===innerWidth'), ('shadow results overflow',width)
  print(width, 'PASS','page errors:',errs[:5])
  assert not errs, errs
  context.close()
 check_desk(browser)
 browser.close()
