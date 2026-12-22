"use strict";
(() => {
  const el=$("#signalAudit");if(!el)return;
  let doc=null,failed=false,busy=false,at=0,limit=20;
  const labels={taken:"Найден вход",busy:"Занята позиция",blocked:"Отказ",missed:"Без входа и отказа",unknown:"Неизвестно"};
  const reasons={...{fallback_candles:"Только резервные свечи",entry_identity_missing:"Нет ID или направления",contradictory_candle:"Противоречивые сигналы"},paused:"Входы на паузе",market_qty_cap:"Лимит количества",demo_risk_budget:"Лимит риска",side_count:"Лимит стороны",open_risk:"Лимит общего риска",inactive_pair:"Нет допуска"};
  const source={exchange:"Bybit · закрытые свечи",bot:"Резерв · свечи бота",fallback:"Резерв · не подтверждён",unavailable:"Недоступно"};
  const options=Object.entries(labels).map(([k,t])=>'<option value="'+k+'">'+t+'</option>').join("");
  const time=t=>t&&Number.isFinite(Date.parse(t))?new Date(t).toLocaleString("ru-RU",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}):"—";
  const fmt=(v,d=0)=>typeof v==="number"&&Number.isFinite(v)?nf(v,d):"—";
  const metric=(k,v)=>'<div class="mobile-stat"><span>'+esc(k)+'</span><strong>'+esc(v)+'</strong></div>';
  el.innerHTML='<p class="mobile-muted">Один ID сделки — не более одного сигнала того же направления. Сверка по времени не доказывает причинность. Резервные свечи не считаются полноценным покрытием.</p><div class="audit-toolbar"><label>Монета или стратегия<input id="saQ" type="search" placeholder="MNT…"></label><label>Результат<select id="saVerdict"><option value="">Все</option>'+options+'</select></label><button class="btn" id="saRefresh" type="button">Обновить</button></div><p class="mobile-muted" id="saStatus" aria-live="polite">Загрузка…</p><div id="saSummary" class="mobile-grid"></div><details class="mobile-evidence"><summary>Покрытие по стратегиям</summary><div id="saCoverage"></div></details><div id="saRows"></div><button class="btn" id="saMore" type="button" hidden>Показать ещё</button>';
  function draw(){
    if(!doc){$("#saStatus").textContent=failed?"Сверка недоступна — повторите обновление.":"Ожидание первого обновления.";return;}
    const q=$("#saQ").value.trim().toUpperCase(),v=$("#saVerdict").value;
    const rows=(doc.rows||[]).filter(r=>(!q||String(r.pair+" "+r.tag).toUpperCase().includes(q))&&(!v||r.v===v));
    const c=doc.coverage||{},f=Object.fromEntries(Object.keys(labels).map(k=>[k,rows.filter(r=>r.v===k).length]));
    $("#saStatus").textContent=(failed?"Ошибка обновления · ":Date.now()-Date.parse(doc.ts)>2*3600e3?"Запись старше 2 часов · ":"")+"На "+time(doc.ts)+" · закрытые свечи: "+fmt(c.exchange)+"/"+fmt(c.expected)+" конфигураций · резерв: "+fmt(c.fallback)+" · недоступно: "+fmt(c.unavailable);
    $("#saSummary").innerHTML=metric("Сигналов по фильтру",String(rows.length))+Object.entries(f).map(([k,n])=>metric(labels[k],String(n))).join("");
    $("#saCoverage").innerHTML=(doc.coverage_rows||[]).map(r=>'<p class="mobile-muted"><b>'+esc(pair(r.pair))+'</b> · '+esc(r.strategy)+' · '+esc(source[r.source]||r.source)+'</p>').join("")||'<p class="mobile-muted">Нет данных о покрытии.</p>';
    const open=new Set([...$("#saRows").querySelectorAll("details[open]")].map(x=>x.dataset.key));
    $("#saRows").innerHTML=rows.slice(0,limit).map(r=>'<details class="audit-row" data-key="'+esc(r.key)+'" '+(open.has(r.key)?"open":"")+'><summary><span><b>'+esc(pair(r.pair))+'</b> · '+esc(r.side==="short"?"Шорт":"Лонг")+'<small>'+esc(time(r.close))+' · '+esc(r.tag)+'</small></span><strong class="'+(r.v==="taken"?"pos":r.v==="missed"?"neg":"")+'">'+esc(labels[r.v]||r.v)+'</strong></summary><dl class="audit-fields">'+[["Источник",source[r.source]||r.source||"—"],["ID сделки",r.trade_id??"—"],["Вход",time(r.entry)],["Задержка, с",fmt(r.delay_s)],["Кандидатов на совпадение",fmt(r.candidates)],["Цена сигнальной свечи",fmt(r.signal_reference,8)],["ТФ",r.timeframe||"—"],["Причина",reasons[r.why]||r.why||"—"]].map(([k,v])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd></div>').join("")+'</dl></details>').join("")||'<div class="empty">Нет сигналов по этим фильтрам.</div>';
    $("#saMore").hidden=rows.length<=limit;
  }
  async function load(force=false){
    if(busy||(!force&&(document.hidden||!onTab("overview")||Date.now()-at<60000)))return;
    busy=true;at=Date.now();
    try{const next=await api("/api/signal-audit");if(next?.version===2&&Array.isArray(next.rows)&&Number.isFinite(Date.parse(next.ts))){if(!doc||Date.parse(next.ts)>=Date.parse(doc.ts))doc=next;}else if(next?.status!=="pending")throw Error("invalid");failed=false;}catch(e){failed=true;}finally{busy=false;draw();}
  }
  $("#saQ").addEventListener("input",()=>{limit=20;draw();});
  $("#saVerdict").addEventListener("change",()=>{limit=20;draw();});
  $("#saMore").onclick=()=>{limit+=20;draw();};$("#saRefresh").onclick=()=>load(true);
  setInterval(()=>load(),2000);load();
})();
