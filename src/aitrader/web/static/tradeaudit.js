"use strict";
(() => {
  const el=$("#tradeAudit"); if(!el)return;
  let doc=null, last=0, busy=false, fail=false, limit=20;
  const valid=v=>typeof v==="number"&&Number.isFinite(v);
  const n=(v,d=2)=>valid(v)?nf(v,d):"—";
  const money=v=>valid(v)?sgnUsd(v):"—";
  const date=v=>v&&Number.isFinite(Date.parse(v))?new Date(v).toLocaleString("ru-RU",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}):"—";
  const option=(v,t)=>'<option value="'+v+'">'+t+'</option>';
  const reason={stoploss_on_exchange:"Стоп на бирже",stop_loss:"Стоп",trailing_stop_loss:"Трейлинг-стоп",managed_stop:"Управляемый стоп",roi:"Цель",exit_signal:"Сигнал выхода",force_exit:"Принудительный выход",unknown:"Не установлена"};
  const regime={bull:"Рост BTC",bear:"Падение BTC",mixed:"Смешанный",unknown:"Нет данных"};
  el.innerHTML='<p class="mobile-muted">Вся сверенная история Demo. Ручные закрытия вынесены из статистики стратегий. Причина закрытия и наблюдаемые издержки — факты, не доказательство причинности.</p>'+
    '<div class="audit-toolbar"><label>Монета или стратегия<input id="auditQ" type="search" placeholder="MNT, MACD…" autocomplete="off"></label>'+
    '<label>Результат<select id="auditOutcome">'+option("","Все")+option("loss","Убыток")+option("win","Прибыль")+option("flat","Ноль")+option("unknown","Неизвестен")+'</select></label>'+
    '<label>Сторона<select id="auditSide">'+option("","Все")+option("long","Лонг")+option("short","Шорт")+'</select></label>'+
    '<label>Сделки<select id="auditScope">'+option("strategy","По стратегиям")+option("manual","Ручные")+option("all","Все вместе")+'</select></label>'+
    '<button type="button" class="btn" id="auditRefresh">Обновить</button></div><p id="auditStatus" class="mobile-muted" aria-live="polite">Загрузка…</p>'+
    '<div id="auditSummary" class="mobile-grid"></div><div id="auditRows"></div><button type="button" id="auditMore" class="btn" hidden>Показать ещё</button>';
  function metric(k,v,t=""){return '<div class="mobile-stat"><span>'+esc(k)+'</span><strong class="'+t+'">'+esc(v)+'</strong></div>';}
  function details(r){
    const items=[["Вход",date(r.open)],["Выход",date(r.close)],["Сигнал входа",({matched:r.entry_match_version===2?"Совпадение ID, стороны и времени":"Старое совпадение по времени (не подтверждено)",legacy_unverified:"Старое совпадение по времени (не подтверждено)",conflict:"Конфликт идентификаторов",unverified:"Нет достаточных данных"})[r.entry_signal_status]||"Нет достаточных данных"],["Сигнальная свеча",date(r.entry_signal_evidence)],["Источник сигнала",r.entry_signal_source==="exchange"?"Закрытые свечи Bybit":r.entry_signal_source==="bot"?"Свечи бота (резерв)":"—"],["Задержка входа, с",n(r.entry_delay_s,0)],["Возможных совпадений",n(r.entry_signal_candidates,0)],["Цена сигнальной свечи",n(r.entry_signal_reference,8)],["Отклонение от свечи, б.п. (не проскальзывание)",n(r.entry_reference_move_bps,2)],["Режим на входе",regime[r.regime]||"Нет данных"],["Цена выхода (средняя)",n(r.weighted_exit,8)],["Исполнений выхода",n(r.exit_fills,0)],["Время между исполнениями, с",n(r.exit_span_s)],["Результат в R",n(r.initial_r)],["Наблюдаемый MFE / MAE, R",n(r.observed_mfe_r)+" / "+n(r.observed_mae_r)],["Проскальзывание стопа, $",n(r.stop_slippage_quote)],["Ухудшение дробного выхода, $",n(r.split_adverse_quote)],["Комиссии входа / выхода, $",n(r.fee_open_cost)+" / "+n(r.fee_close_cost)],["Фандинг по журналу, $",n(r.reported_funding)],["Gross − net, $ (не только комиссии)",n(r.gross_minus_net)],["Тип наблюдения",r.evidence==="prospective"?"Проспективное":"Диагностическое"],["Данные исполнения",r.data_complete?"Основные поля доступны":"Частично отсутствуют"]];
    return '<dl class="audit-fields">'+items.map(([k,v])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd></div>').join("")+'</dl>';
  }
  function draw(){
    const status=$("#auditStatus"), rowsEl=$("#auditRows"), summary=$("#auditSummary");
    if(!doc){status.textContent=fail?"Аудит недоступен — повторите обновление.":busy?"Загрузка…":"Аудит ещё не сформирован.";return;}
    const q=$("#auditQ").value.trim().toUpperCase(), outcome=$("#auditOutcome").value, side=$("#auditSide").value,scope=$("#auditScope").value;
    const rows=Object.values(doc.trades||{}).filter(r=>(!q||String(r.pair+" "+r.strategy).toUpperCase().includes(q))&&(!outcome||r.outcome===outcome)&&(!side||r.side===side)&&(scope==="all"||(scope==="manual"?r.manual:!r.manual))).sort((a,b)=>(Date.parse(b.close)||0)-(Date.parse(a.close)||0));
    const pnls=rows.map(r=>r.pnl).filter(valid),gp=pnls.reduce((a,v)=>a+Math.max(v,0),0),gl=pnls.reduce((a,v)=>a-Math.min(v,0),0),net=pnls.reduce((a,v)=>a+v,0);
    const stale=Date.now()-Date.parse(doc.ts)>30*60e3;
    status.textContent=(fail?"Ошибка обновления · ":stale?"Запись старше 30 минут · ":"")+"Данные на "+date(doc.ts)+" · найдено "+rows.length+" из "+Object.keys(doc.trades||{}).length+" · P&L известен: "+pnls.length+" · неполные данные: "+rows.filter(r=>!r.data_complete).length;
    summary.innerHTML=metric("Чистый P&L",pnls.length?money(net):"—",pnls.length?cls(net):"")+metric("PF выборки",gl?n(gp/gl):gp?"Без убытков":"—")+metric("Выигрыши",String(pnls.filter(v=>v>0).length))+metric("Убытки",String(pnls.filter(v=>v<0).length));
    const expanded=new Set([...rowsEl.querySelectorAll("details[open]")].map(x=>x.dataset.id));
    rowsEl.innerHTML=rows.length?rows.slice(0,limit).map(r=>'<details class="audit-row" data-id="'+esc(r.id)+'" '+(expanded.has(String(r.id))?"open":"")+'><summary><span><b>'+esc(pair(r.pair))+'</b> · '+esc(r.side==="short"?"Шорт":"Лонг")+' <small>'+esc(reason[r.reason]||r.reason||"—")+' · '+esc(date(r.close))+'</small></span><strong class="'+(valid(r.pnl)?cls(r.pnl):"")+'">'+esc(money(r.pnl))+'</strong></summary><p class="mobile-muted">'+esc(r.strategy||"Стратегия неизвестна")+(r.manual?" · ручное закрытие":"")+'</p>'+details(r)+'</details>').join(""):'<div class="empty">Нет сделок по этим фильтрам.</div>';
    $("#auditMore").hidden=rows.length<=limit;$("#auditMore").textContent="Показать ещё "+Math.min(20,Math.max(0,rows.length-limit));
  }
  async function load(force=false){
    if(busy||(!force&&(document.hidden||!onTab("overview")||Date.now()-last<60000)))return;
    busy=true;last=Date.now();
    try{const next=await api("/api/trade-audit");if(next?.trades&&Number.isFinite(Date.parse(next.ts))){if(!doc||Date.parse(next.ts)>=Date.parse(doc.ts))doc=next;}else if(next?.status!=="pending")throw Error("invalid audit");fail=false;}catch(e){fail=true;}finally{busy=false;draw();}
  }
  ["auditQ","auditOutcome","auditSide","auditScope"].forEach(id=>$("#"+id).addEventListener(id==="auditQ"?"input":"change",()=>{limit=20;draw();}));
  $("#auditMore").onclick=()=>{limit+=20;draw();};$("#auditRefresh").onclick=()=>load(true);
  setInterval(()=>load(),2000);load();
})();
