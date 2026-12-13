"""Generate Pine v6 from chart features or frozen research signals."""
import math
import re
from datetime import datetime
from functools import lru_cache

from indicators import pine_expression

class UnsupportedFeature(ValueError):pass

def make_pine(p, replay=None):
    expressions={}; lines=[]; subexpressions={}
    def feature(name):
        if name in expressions:return expressions[name]
        def dep(n):return feature(n)
        if name.startswith('GP:'):
            def expression(z):
                m=re.fullmatch(r'(add|sub|mul|div|abs|neg|tanh|min|max)\((.*)\)',z)
                if not m:return dep(z)
                op,inner=m.groups();level=0;parts=[];start=0
                for i,ch in enumerate(inner):
                    if ch=='(':level+=1
                    elif ch==')':level-=1
                    elif ch==',' and level==0:parts.append(inner[start:i]);start=i+1
                parts.append(inner[start:]);args=[parse(x) for x in parts];a=args[0]
                if op=='abs':return f'math.abs({a})'
                if op=='neg':return f'(-({a}))'
                if op=='tanh':return f'(2/(1+math.exp(-2*math.max(-50,math.min(50,{a}))))-1)'
                b=args[1]
                if op=='div':return f'(math.abs({b})>1e-8 ? ({a})/({b}) : na)'
                expr=f'math.{op}({a},{b})' if op in ('min','max') else f'(({a})'+{'add':'+','sub':'-','mul':'*'}[op]+f'({b}))'
                return f'math.max(-1e6,math.min(1e6,{expr}))'
            def parse(z):
                if z in subexpressions:return subexpressions[z]
                value=expression(z)
                if re.fullmatch(r'(add|sub|mul|div|abs|neg|tanh|min|max)\(.*\)',z):
                    var=f'gp{len(subexpressions)}';lines.append(f'{var} = {value}');subexpressions[z]=var;return var
                return value
            expr=parse(name[3:]);v=f'f{len(expressions)}';expressions[name]=v;lines.append(f'{v} = {expr} // {name}');return v
        for sep,op in [(' minus ','-'),(' divided by ','/')]:
            if sep in name:
                a,b=name.split(sep,1);x,y=dep(a),dep(b);expr=f'{x} - {y}' if op=='-' else f'(math.abs({y}) > 1e-15 ? {x} / {y} : na)';break
        else:
            extra = pine_expression(name)
            m=re.fullmatch(r'(.+) (slope|previous) (\d+)',name) if extra is None else None
            if m:
                x=dep(m[1]);expr=f'{x} - {x}[{m[3]}]' if m[2]=='slope' else f'{x}[{m[3]}]'
            else:
                base={'body / ATR':'(close-open)/atr0','upper wick / ATR':'(high-math.max(open,close))/atr0','lower wick / ATR':'(math.min(open,close)-low)/atr0','close location':'(close-low)/(high-low+1e-15)','range / ATR':'(high-low)/atr0','ATR / price':'atr0/close','MACD 12/26':'macd0/atr0','MACD histogram 12/26/9':'(macd0-ta.ema(macd0,9))/atr0'}
                if name in base:expr=base[name]
                elif extra is not None:expr=extra
                else:
                    m=re.fullmatch(r'(.+) (\d+)',name)
                    if not m:raise UnsupportedFeature(name)
                    kind,n=m[1],int(m[2]);ret=f'(close/close[{n}]-1)';sd=f'ta.stdev(close,{n},false)';ma=f'ta.sma(close,{n})';body='body0'
                    options={'return':ret,'zscore':f'(close-{ma})/({sd}+1e-15)','RSI':f'rsi_pd({n})','volume ratio':f'volume/(ta.sma(volume,{n})+1e-15)','breakout high':f'(close-ta.highest(high[1],{n}))/atr0','breakout low':f'(close-ta.lowest(low[1],{n}))/atr0','EMA distance':f'(close-ta.ema(close,{n}))/atr0','volatility':f'ta.stdev(ret1,{n},false)','path efficiency':f'math.abs(close-close[{n}])/(math.sum(math.abs(ta.change(close)),{n})+1e-15)','body lag':f'{body}[{n}]','return lag':f'ret1[{n}]','volatility regime':f'ta.stdev(ret1,{n},false)/(ta.stdev(ret1,{n*4},false)+1e-15)','volume shock':f'(volume-ta.sma(volume,{n}))/(ta.stdev(volume,{n},false)+1e-15)','return skew':f'skew_pd(ret1,{n})','direction entropy':f'entropy_pd({n})','sign mutual information':f'mi_pd({n})','return acceleration':f'{ret}-(close[{n}]/close[{2*n}]-1)','positive return fraction':f'ta.sma(ret1>0?1.0:0.0,{n})','lag1 autocorrelation':f'ta.correlation(ret1,ret1[1],{n})','body imbalance':f'math.sum({body},{n})/(math.sum(math.abs({body}),{n})+1e-15)','compression':f'(ta.highest(high,{n})-ta.lowest(low,{n}))/(atr0*{n})','volume-price correlation':f'ta.correlation(ret1,volume/volume[1]-1,{n})','bollinger width':f'4*{sd}/({ma}+1e-15)','bollinger position':f'(close-{ma})/(2*{sd}+1e-15)'}
                    if kind not in options:raise UnsupportedFeature(name)
                    expr=options[kind]
        v=f'f{len(expressions)}';expressions[name]=v;lines.append(f'{v} = {expr} // {name}');return v
    side = p["direction"] == "LONG"
    sign = 1 if side else -1
    direction = "strategy.long" if side else "strategy.short"
    cost = (p["fee_bp_per_side"] + p["spread_slippage_bp_per_side"]) / 100
    history = p["history"]
    symbol, interval = p["symbol"], p["interval"]
    step = (1440 if interval == "D" else int(interval)) * 60000
    start = _stamp(history["selection_start"])
    end = _stamp(history["holdout_start"])
    minimum_bar = "bar_index >= 200"
    if replay is None:
        cond = []
        for i, condition in enumerate(p["conditions"]):
            source = feature(condition["feature"])
            threshold = _number(condition["threshold"])
            op = condition["operator"]
            if op in ("<", ">"):
                expr = f"{source} {op} {threshold}"
            elif op in ("cross above", "cross below"):
                func = "crossover" if op == "cross above" else "crossunder"
                expr = f"ta.{func}({source}, {threshold})"
            else:
                raise UnsupportedFeature(f"Operator: {op}")
            lines.append(f"cond{i} = {expr}")
            cond.append(f"cond{i}")
        lines.append("rawSignal = " + " and ".join(cond))
        lines.append("signal = rawSignal" + (" and not rawSignal[1]" if p["signal_mode"] == "onset" else ""))
        dates = f'startTime = input.time({start}, "Start (selection)")\nendTime = input.time({end}, "End (exclusive)")'
        mode = "Chart signals. Applies frozen conditions on the selected chart."
    else:
        stamp, bits = replay
        if int(stamp) != start or len(bits) * step != end - start:
            raise ValueError("Сигналы не совпадают с границами периода отбора.")
        lines.append(replay_lines(bits, step))
        dates = f"int startTime = {start}\nint endTime = {end}"
        mode = "Historical replay. Frozen selection signals from the local Bybit snapshot, including external inputs. No signals outside that period."
        minimum_bar = "true"
    if "training_start" in history:
        first_calculated = _stamp(history["training_start"])
        minimum_bar = f"time >= {first_calculated}"
    return f'''//@version=6
strategy("BPE {symbol} {interval} {p['id']}", overlay=true, pyramiding=0, default_qty_type=strategy.percent_of_equity, default_qty_value=99, commission_type=strategy.commission.percent, commission_value={_number(cost)}, process_orders_on_close=false, calc_on_order_fills=false, margin_long=100, margin_short=100)
// {mode}
// Chart: BYBIT:{symbol}.P · {interval}. Standard candles.
// TradingView fills, tick rounding and EMA warm-up can differ. Funding, ATR-based fill slippage and engine liquidation logic remain in the local backtest.
{dates}
chartOK = chart.is_standard and syminfo.prefix == "BYBIT" and syminfo.ticker == "{symbol}.P" and timeframe.in_seconds() == {step // 1000}
if barstate.isfirst and not chartOK
    runtime.error("Use standard candles on BYBIT:{symbol}.P, interval {interval}.")
ret1 = close/close[1]-1
atr0 = ta.ema(ta.tr(true),27) // alpha=1/14, like pandas adjust=false
body0 = (close-open)/atr0
macd0 = ta.ema(close,12)-ta.ema(close,26)
rsi_pd(n) =>
    u = ta.ema(math.max(ta.change(close),0),2*n-1)
    d = ta.ema(math.max(-ta.change(close),0),2*n-1)
    100*u/(u+d+1e-15)
ema_slope(n) =>
    e = ta.ema(close,n)
    e-e[3]
macd_hist(fast, slow, n) =>
    m = ta.ema(close,fast)-ta.ema(close,slow)
    m-ta.ema(m,n)
stoch_k(n) =>
    l = ta.lowest(low,n)
    h = ta.highest(high,n)
    100*(close-l)/(h-l+1e-15)
stoch_spread(n, smooth) =>
    k = stoch_k(n)
    k-ta.sma(k,smooth)
donchian_pos(n) =>
    l = ta.lowest(low[1],n)
    h = ta.highest(high[1],n)
    (close-l)/(h-l+1e-15)-0.5
mfi_pd(n) =>
    f = hlc3*volume
    d = ta.change(hlc3)
    u = math.sum(d>0?f:0.0,n)
    l = math.sum(d<0?f:0.0,n)
    100*u/(u+l+1e-15)
skew_pd(x, n) =>
    mu = ta.sma(x,n)
    m2 = math.max(0,ta.sma(x*x,n)-mu*mu)
    m3 = ta.sma(x*x*x,n)-3*mu*ta.sma(x*x,n)+2*mu*mu*mu
    m2 <= 1e-30 ? 0.0 : math.sqrt(n*(n-1.0))/(n-2.0)*m3/math.pow(m2,1.5)
entropy_pd(n) =>
    p = math.max(1e-15,math.min(1-1e-15,ta.sma(ret1>0?1.0:0.0,n)))
    -(p*math.log(p)+(1-p)*math.log(1-p))/math.log(2)
mi_term(j,p) =>
    j*math.log((j+1e-15)/(p+1e-15))/math.log(2)
mi_pd(n) =>
    x = ret1>0?1.0:0.0
    y = x[1]
    px = ta.sma(x,n)
    py = ta.sma(y,n)
    j11 = ta.sma(x*y,n)
    j10 = ta.sma(x*(1-y),n)
    j01 = ta.sma((1-x)*y,n)
    j00 = ta.sma((1-x)*(1-y),n)
    mi_term(j11,px*py)+mi_term(j10,px*(1-py))+mi_term(j01,(1-px)*py)+mi_term(j00,(1-px)*(1-py))
{chr(10).join(lines)}
var float atrEntry = na
var float best = na
var float stopLevel = na
var float takeLevel = na
var int signalBar = na
closedNow = strategy.closedtrades > nz(strategy.closedtrades[1],0)
enter = barstate.isconfirmed and signal and time >= startTime and time + ({p['horizon_bars']}+1)*timeframe.in_seconds()*1000 <= endTime and {minimum_bar} and strategy.position_size == 0 and not closedNow
if enter
    atrEntry := atr0
    signalBar := bar_index
    best := na
    stopLevel := na
    takeLevel := na
    strategy.entry("E", {direction})
    strategy.exit("X", "E", loss=math.max(1,math.round(atrEntry*{p['stop_atr']}/syminfo.mintick)), profit=math.max(1,math.round(atrEntry*{p['take_atr']}/syminfo.mintick)))
if strategy.position_size != 0
    ep = strategy.position_avg_price
    if na(best)
        best := ep
        stopLevel := ep - ({sign})*atrEntry*{p['stop_atr']}
        takeLevel := ep + ({sign})*atrEntry*{p['take_atr']}
    best := {'math.max(best,high)' if side else 'math.min(best,low)'}
    if {p['trail_atr']} > 0
        stopLevel := {'math.max(stopLevel,best-atrEntry*'+str(p['trail_atr'])+')' if side else 'math.min(stopLevel,best+atrEntry*'+str(p['trail_atr'])+')'}
    strategy.exit("X", "E", stop=stopLevel, limit=takeLevel)
    if bar_index-signalBar >= {p['horizon_bars']} or time_close >= endTime
        strategy.close("E", immediately=true)
plotshape(enter, title="Entry signal", style=shape.triangle{'up' if side else 'down'}, location=location.{'belowbar' if side else 'abovebar'}, color=color.{'lime' if side else 'red'}, size=size.tiny)
'''


ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
CHUNK = 2048


def _number(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Pine требует конечные численные параметры.")
    return format(value, ".17g") if not value.is_integer() else f"{value:.1f}"


def _stamp(value):
    return int(datetime.fromisoformat(value).timestamp() * 1000)


def encode_signals(bits):
    letters = []
    for start in range(0, len(bits), 6):
        index = sum(int(bool(bit)) << j for j, bit in enumerate(bits[start:start+6]))
        letters.append(ALPHABET[index])
    return "".join(letters)


def replay_lines(bits, step):
    if not len(bits):
        raise ValueError("Пустой период воспроизведения сигналов.")
    payload = encode_signals(bits)
    chunks = ", ".join(f'"{payload[i:i+CHUNK]}"' for i in range(0, len(payload), CHUNK))
    return f"""var array<string> replayData = array.from({chunks})
replaySignal(int barTime) =>
    bool matched = false
    if barTime >= startTime and barTime < endTime and (barTime-startTime) % {step} == 0
        int slot = int(math.floor((barTime-startTime)/{step}))
        int letter = int(math.floor(slot/6.0))
        int offset = letter % {CHUNK}
        string block = array.get(replayData, int(math.floor(letter/{CHUNK}.0)))
        string ch = str.substring(block, offset, offset+1)
        int mask = str.pos("{ALPHABET}", ch)
        matched := int(math.floor(mask/math.pow(2,slot%6)))%2 == 1
    matched
signal = replaySignal(time)"""


@lru_cache(maxsize=4096)
def supported_feature(name):
    p = {"symbol":"TESTUSDT", "interval":"60", "id":"probe", "conditions":[
        {"feature":name, "operator":">", "threshold":0.}],
        "direction":"LONG", "fee_bp_per_side":5.5, "spread_slippage_bp_per_side":3.,
        "history":{"selection_start":"2020-01-01T00:00:00+00:00","holdout_start":"2021-01-01T00:00:00+00:00"},
        "signal_mode":"state", "horizon_bars":6, "stop_atr":2., "take_atr":3., "trail_atr":0.}
    try:
        make_pine(p)
    except UnsupportedFeature:
        return False
    return True
