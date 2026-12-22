"use strict";
(() => {
  const RAW = "https://raw.githubusercontent.com/mailzastraze-ctrl/bybit-ai-trader/main/research/shadow-book/compact.json";
  let snapshot = null, failed = false, loading = false, attempted = 0, last = "";
  const valid = v => typeof v === "number" && Number.isFinite(v);
  const number = (v, d=0) => valid(v) ? nf(v,d) : "—";
  const date = v => v && Number.isFinite(Date.parse(v)) ? new Date(v).toLocaleString("ru-RU", {day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}) : "—";
  const money = v => valid(v) ? sgnUsd(v).replace(" $"," USDT") : "—";
  const signed = v => valid(v) ? (v>0?"+":"")+nf(v,2)+"%" : "—";
  const safeTone = v => valid(v) ? cls(v) : "";
  function stat(label,value,tone="") { return '<div class="mobile-stat"><span>'+esc(label)+'</span><strong class="'+tone+'">'+esc(value)+'</strong></div>'; }
  function button(text,target) { return '<button class="btn mobile-action" type="button" data-jump="'+target+'">'+esc(text)+' <span aria-hidden="true">›</span></button>'; }
  const plainUsd = v => valid(v) ? number(v,2)+" USDT" : "—";
  const field = (label, value) => '<div><dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd></div>';
  const skips = {
    position_open:"позиция уже открыта", insufficient_wallet:"не хватило маржи",
    invalid_atr:"нет ATR", ambiguous:"одновременно лонг и шорт", size_rejected:"размер ниже минимума",
  };
  function walletRow(row) {
    const title = row.coin+" · "+(row.signal_frame_minutes ? row.signal_frame_minutes+"m" : row.timeframe);
    const statuses = {pending:"ни одной закрытой свечи после заморозки", unavailable:"котировки недоступны",
      mismatch:"расчёт не сошёлся с журналом"};
    const verified = row.status === "verified";
    let hint = statuses[row.status];
    if (verified) {
      hint = number(row.closed)+" закр. · "+number(row.open)+" откр.";
      if (row.signals===0) hint += " · сигналы отсутствовали";
      else if (valid(row.signals)) hint += " · сигналов "+number(row.signals);
      else hint += " · журнал сигналов недоступен";
    }
    let details = "";
    if (verified) {
      const pf = valid(row.profit_factor) ? number(row.profit_factor,2) :
        row.winning_pnl_usdt>0 ? "— · нет убыточных сделок" : row.closed ? "— · сумма убытков 0" : "— · ещё нет закрытий";
      const reasons = Object.entries(row.skips || {}).map(([k,n])=>number(n)+" · "+(skips[k] || k));
      details = '<dl class="audit-fields">'+
        field("Конечный капитал",plainUsd(row.equity_usdt))+
        field("Выигрышные сделки",money(row.winning_pnl_usdt))+
        field("Убыточные сделки",money(-row.losing_pnl_usdt))+
        field("Чистый P&L закрытых",money(row.closed_pnl_usdt))+
        field("Оценка открытой",money(row.open_pnl_usdt))+
        field("PF закрытых",pf)+
        field("Номинал первого входа",plainUsd(row.first_trade_notional_usdt))+
        field("Наблюдение после заморозки",number(row.hours,1)+" ч · по "+date(row.through))+'</dl>'+
        (reasons.length?'<p class="mobile-muted">Пропущенные сигналы · '+esc(reasons.join(" · "))+'</p>':"");
    }
    return '<details class="audit-row shadow-wallet-row" data-wallet-key="'+esc("solo:"+row.id)+'">'+
      '<summary><span>'+esc(title)+'<small>'+esc(hint || "Статус неизвестен")+'</small></span>'+
      '<strong class="'+(verified?safeTone(row.return_pct):"")+'">'+esc(verified?signed(row.return_pct):"—")+'</strong></summary>'+
      details+'</details>';
  }
  function snapshotStatus() {
    const stale = Date.now()-Date.parse(snapshot.end)>3*3600e3;
    return '<div class="mobile-status '+(failed||stale?'mobile-warning':'')+'">'+
      esc((failed?"Ошибка обновления · ":stale?"Запись старше 3 часов · ":"")+"Данные по "+date(snapshot.end))+'</div>';
  }
  function wallets() {
    if (!snapshot) return "";
    const w = snapshot.wallets;
    if (!w || !Array.isArray(w.composition)) {
      return '<p class="mobile-muted">Сверка отдельных кошельков загрузится со следующим снимком тени.</p>';
    }
    const rows = [...w.composition].sort((a,b)=>{
      const rank = x => x.status!=="verified"?2:x.closed||x.open?0:1;
      return rank(a)-rank(b) || (b.return_pct??-Infinity)-(a.return_pct??-Infinity) || String(a.coin).localeCompare(String(b.coin));
    });
    const checks = w.checks || {}, pooled = w.portfolio;
    const noTrade = rows.filter(r=>r.status==="verified" && !r.closed && !r.open);
    const other = rows.filter(r=>!noTrade.includes(r));
    const portfolio = pooled ? '<details class="mobile-evidence shadow-wallet-group" data-wallet-key="portfolio">'+
      '<summary>Общий портфель · '+esc(signed(pooled.return_pct))+'</summary>'+
      '<p class="mobile-muted">'+esc(number(pooled.members)+" стратегий · "+number(pooled.leverage)+"× · "+
      number(pooled.target_share_pct,2)+"% кошелька на вход (≈ "+plainUsd(pooled.start_target_usdt)+" на старте).")+
      (pooled.separate?' SOL с 15-минутными свечами ведётся отдельно.':'')+'</p>'+
      '<div class="mobile-grid">'+stat("Капитал на старте",plainUsd(pooled.start_usdt))+
      stat("Изменение капитала","≈ "+money(pooled.pnl_usdt_approx),safeTone(pooled.pnl_usdt_approx))+
      stat("PF закрытых",number(pooled.profit_factor,2))+stat("Сделок закрыто / открыто",number(pooled.closed)+" / "+number(pooled.open))+'</div>'+
      (valid(pooled.winning_pnl_usdt_approx)?
        '<p class="mobile-muted">Оценка PF · '+esc(plainUsd(pooled.winning_pnl_usdt_approx)+" ÷ "+
        plainUsd(pooled.losing_pnl_usdt_approx)+" ≈ "+number(pooled.profit_factor,2))+'</p>':"")+
      '<p class="mobile-muted">Суммы в USDT восстановлены из опубликованных округлённых метрик.</p></details>':
      '<p class="mobile-muted">Расчёт общего портфеля недоступен.</p>';
    return '<div class="shadow-wallets" aria-label="Капитал в тени"><h3>Отдельные кошельки · '+esc(number(w.target_share_pct)+"%")+'</h3>'+snapshotStatus()+
      '<p class="mobile-muted">'+esc(plainUsd(w.initial_usdt)+" на стратегию · "+number(w.leverage)+"× · "+
      "вход на весь доступный остаток с учётом комиссии и округления объёма.")+'</p>'+
      '<p class="mobile-muted shadow-wallet-check">'+esc("Сверено с журналом: "+number(checks.verified)+
        " · расхождений: "+number(checks.mismatch)+(checks.unavailable?" · недоступно: "+number(checks.unavailable):""))+'</p>'+
      other.map(walletRow).join("")+(noTrade.length?
        '<details class="mobile-evidence shadow-wallet-group" data-wallet-key="zero">'+
        '<summary>Без входов · '+esc(number(noTrade.length))+'</summary>'+noTrade.map(walletRow).join("")+'</details>':"")+
      '<p class="mobile-muted">PF делит сумму P&L выигрышных сделок на модуль суммы P&L убыточных. Доходность использует стартовый капитал, включая оценку открытой позиции.</p>'+
      portfolio+'</div>';
  }
  function snap(showStatus=true) {
    // Full and compact are independently fetched; never display a mismatched endpoint as newer evidence.
    const c = snapshot?.coverage, a = snapshot?.attribution?.all;
    if (!snapshot || !c || !a) return '<p class="mobile-muted">'+(failed?"Сводка тени недоступна.":"Загрузка сводки тени…")+'</p>';
    const d=snapshot.dependence?.all || {}, group=snapshot.groups?.C, long=snapshot.attribution?.['side:long'], short=snapshot.attribution?.['side:short'];
    return (showStatus?snapshotStatus():"")+
      '<div class="mobile-grid">'+stat("Актуальные",number(c.current)+" / "+number(c.total))+stat("Закрыто",number(c.current_closed))+
      stat("PF всех сделок",number(a.pf,2))+stat("Общий портфель · PF",number(group?.pf===99?null:group?.pf,2))+'</div>'+
      '<p class="mobile-muted">Архив делистингов: '+number(c.delisted)+'; не подтверждены до конца торгов: '+number(c.delisted-c.delisted_complete)+'. '+(group?.standalone_15m?"SOL 15m — отдельно от PF группы C.":"")+'</p>'+
      '<details class="mobile-evidence"><summary>Зависимость сделок и размер выборки</summary><div class="mobile-grid">'+stat("Уникальные события",number(d.unique_events))+stat("Группы монета/день/сторона",number(d.clusters))+stat("Дней входа (UTC)",number(d.entry_days))+stat("Доля крупнейшей группы",number(d.largest_cluster_share_pct,2)+"%")+stat("Среднее по группам",signed(d.cluster_mean_ret_pct),safeTone(d.cluster_mean_ret_pct))+stat("Равный вес дней",signed(d.day_mean_ret_pct),safeTone(d.day_mean_ret_pct))+stat("Лонги · PF / сделки",number(long?.pf,2)+" / "+number(long?.n))+stat("Шорты · PF / сделки",number(short?.pf,2)+" / "+number(short?.n))+'</div>'+
      '<p class="mobile-muted">Только актуальные закрытые сделки, без точных дублей рецепта и события. Группы и дни всё ещё зависимы; это описательная статистика, не независимый экзамен. Доходности не складываются в портфель. На допуск не влияет.</p></details>';
  }
  function draw() {
    const ov=S.ov, d=ov?.company?.demo, b=ov?.demo_book, error=S.err||!ov;
    const sig=JSON.stringify([d,b?.open_positions,b?.strategies,ov?.bot_up,ov?.entries_paused,ov?.kill_switch,!!S.err,snapshot?.generated,!!snapshot?.wallets,failed,S.updated?.getTime()]);
    if(sig===last) return; last=sig;
    const home=$("#mobileOverview"), detail=$("#shadowCompact");
    if(home) {
      const opened=home.querySelector(".mobile-evidence")?.open;
      home.innerHTML='<div class="mobile-hero"><div class="mobile-eyebrow">BYBIT DEMO · ВИРТУАЛЬНЫЙ КАПИТАЛ</div><h1>Торговая компания</h1>'+
      '<p class="mobile-status '+(error||!ov.bot_up?'mobile-warning':'')+'">'+esc(error?'Данные бота недоступны':ov.bot_up?'Бот онлайн':'Бот не отвечает')+(S.updated?' · '+esc(date(S.updated)):'')+'</p>'+
      '<div class="mobile-balance"><span>Закрытый P&L'+(error&&d?' · последний снимок':'')+'</span><strong class="'+safeTone(d?.closed_pnl)+'">'+esc(money(d?.closed_pnl))+'</strong></div>'+
      '<div class="mobile-grid">'+stat("Открытый P&L",money(d?.open_pnl),safeTone(d?.open_pnl))+stat("Позиций",number(b?.open_positions))+stat("Закрытых сделок",number(d?.closed))+stat("PF закрытых",number(d?.pf,2))+'</div>'+
      '<p class="mobile-muted">Стратегий: '+number(b?.strategies)+' · '+(ov?.kill_switch?'аварийный стоп':error||!ov?.bot_up?'статус защиты неизвестен':ov?.entries_paused?'входы на паузе':'проверка статуса защиты — в разделе Демо')+'</p>'+
      '<div class="mobile-actions">'+button("Позиции","positions")+button("Аудит сделок","tradeAudit")+button("Сверка входов","signalAudit")+'</div></div>'+
      '<div class="mobile-panel"><h2>Виртуальная торговля</h2>'+snap()+button("Все стратегии в тени","sbook")+'</div>';
      if(opened&&home.querySelector(".mobile-evidence")) home.querySelector(".mobile-evidence").open=true;
    }
    if(detail) {
      const html=wallets()+snap(!Array.isArray(snapshot?.wallets?.composition));
      if(detail.dataset.rendered!==html) {
        const opened = new Set([...detail.querySelectorAll("details[open]")].map(x=>x.dataset.walletKey || "dependence"));
        detail.innerHTML=html; detail.dataset.rendered=html;
        for (const item of detail.querySelectorAll("details")) item.open = opened.has(item.dataset.walletKey || "dependence");
      }
    }
  }
  async function load() {
    if(document.hidden || (!onTab("home")&&!onTab("overview")) || loading || Date.now()-attempted< (failed?60e3:300e3)) return;
    attempted=Date.now();loading=true;
    try{
      const r=await fetch(RAW+"?t="+Math.floor(Date.now()/300000),{cache:"no-store"});
      if(!r.ok)throw Error(r.status);
      const v=await r.json();
      if(v.schema!==1||!Number.isFinite(Date.parse(v.end))||!v.coverage||!v.attribution)throw Error("invalid compact");
      if(!snapshot||Date.parse(v.end)>=Date.parse(snapshot.end))snapshot=v;
      failed=false;
    }catch(e){failed=true;} finally{loading=false;draw();}
  }
  function jump(target,tries=0) {
    const el=document.getElementById(target);
    if(!el){if(tries<12)setTimeout(()=>jump(target,tries+1),350);return;}
    const section=el.closest("section");
    if(section?.classList.contains("folded"))section.querySelector("h2")?.click();
    section?.scrollIntoView({block:"start",behavior:"auto"}); if(section)window.scrollBy(0,-80);
  }
  document.addEventListener("click",e=>{
    const b=e.target.closest("[data-jump]");if(!b)return;
    setTab("overview");setTimeout(()=>jump(b.dataset.jump),50);
  });
  window.ShadowCompact = {state: () => snapshot};
  setInterval(()=>{draw();load();},2000);
  draw();load();
})();
