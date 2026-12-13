package main

import (
	"fmt"
	"math"
	"strconv"
	"strings"
)

func number(v float64) string {
	return strconv.FormatFloat(v, 'f', -1, 64)
}

func pineSignal(c config) string {
	e := c.Entry
	spec := families[e.Family]
	level := spec.Levels[e.Level]
	long := e.Side > 0
	switch spec.Key {
	case "rsi_revert", "rsi_impulse":
		if long {
			return "ta.crossover(rs, " + number(level) + ")"
		}
		return "ta.crossunder(rs, " + number(100-level) + ")"
	case "z_revert":
		if long {
			return "ta.crossover(z, " + number(-level) + ")"
		}
		return "ta.crossunder(z, " + number(level) + ")"
	case "channel", "squeeze":
		border, op := "upper", "crossover"
		if !long {
			border, op = "lower", "crossunder"
		}
		lvl := level
		if spec.Key == "squeeze" {
			lvl = 0
		}
		signal := fmt.Sprintf("ta.%s(c, %s + side * %s * a[1])", op, border, number(lvl))
		if spec.Key == "squeeze" {
			signal += " and a[1] <= " + number(level) + " * aRef[1]"
		}
		return signal
	case "false_break":
		if long {
			return "l < lower - " + number(level) + " * a[1] and c >= lower"
		}
		return "h > upper + " + number(level) + " * a[1] and c <= upper"
	case "ema_cross":
		if long {
			return "ta.crossover(ef, es)"
		}
		return "ta.crossunder(ef, es)"
	case "ema_pullback":
		if long {
			return "ta.crossover(c, ef) and ef > es"
		}
		return "ta.crossunder(c, ef) and ef < es"
	case "macd_cross":
		if long {
			return "ta.crossover(mac, 0)"
		}
		return "ta.crossunder(mac, 0)"
	case "roc_impulse":
		return "ta.crossover(side * (c / c[len] - 1), " + number(level/100) + ")"
	case "stoch_revert", "stoch_break", "mfi_revert", "mfi_break":
		if long {
			return "ta.crossover(osc, " + number(level) + ")"
		}
		return "ta.crossunder(osc, " + number(100-level) + ")"
	case "z_break":
		return "ta.crossover(side * z, " + number(level) + ")"
	case "cci_revert":
		return "ta.crossover(side * osc, " + number(-level) + ")"
	case "cci_break", "efficiency", "cmf":
		return "ta.crossover(side * osc, " + number(level) + ")"
	case "keltner":
		return "ta.crossover(side * (c - ef), " + number(level) + " * a)"
	case "vwap":
		return "ta.crossover(side * (c - anchored), " + number(level) + " * a)"
	case "trix":
		return "ta.crossover(side * osc, " + number(level/100) + ")"
	case "wick":
		if long {
			return "l <= lower and c > origin and origin - l > " + number(level) + " * (h - l)"
		}
		return "h >= upper and c < origin and h - origin > " + number(level) + " * (h - l)"
	case "dmi":
		return "ta.crossover(side * osc, 0) and strength >= " + number(level)
	default:
		panic("unknown signal family")
	}
}

const pineTemplate = `//@version=6
strategy("@TITLE@", overlay=true, pyramiding=0, initial_capital=10000,
     default_qty_type=strategy.percent_of_equity, default_qty_value=100,
     commission_type=strategy.commission.percent, commission_value=0.055,
     slippage=@SLIP@, margin_long=0, margin_short=0,
     process_orders_on_close=false, calc_on_order_fills=false)

// Bybit Atlas | @SYMBOL@ | signals on @FRAME@m, execution on 15m.
// Review on the BYBIT perpetual and load enough 15m history for the desired dates.
// The Strategy Tester uses fixed slippage in ticks and its own OHLC fill order.
// Bybit funding, actual quote turnover and Atlas variable slippage are measured in Atlas.
bool research = input.bool(false, "Ограничить периодом Atlas")
int b0 = @B0@
int b1 = @B1@
int b2 = @B2@
int b3 = @B3@
int b4 = @B4@
int side = @SIDE@
int len = @LENGTH@
int hold15 = @HOLD@

if timeframe.in_seconds() != 900
    runtime.error("Выберите график 15 минут. Таймфрейм сигналов задан внутри скрипта.")
if syminfo.prefix != "BYBIT" or syminfo.ticker != "@SYMBOL@.P"
    runtime.error("Откройте контракт BYBIT:@SYMBOL@.P.")

signalOnFrame() =>
    bool use = not research or (time >= b0 and time < b4)
    float c = use ? close : na
    float h = use ? high : na
    float l = use ? low : na
    float q = use ? volume * close : na
    float tr = na(c[1]) ? h - l : math.max(h - l, math.max(math.abs(h - c[1]), math.abs(l - c[1])))
    float a = ta.rma(tr, 14)
    float aRef = ta.ema(a, 48)
    float delta = ta.change(c)
    float rise = ta.rma(math.max(0, delta), len)
    float fall = ta.rma(math.max(0, -delta), len)
    float rs = rise == 0 and fall == 0 ? 50 : fall == 0 ? 100 : 100 - 100 / (1 + rise / fall)
    float dev = ta.stdev(c, len, true)
    float avg = ta.sma(c, len)
    float z = dev == 0 ? 0 : (c - avg) / dev
    float upper = ta.highest(h, len)[1]
    float lower = ta.lowest(l, len)[1]
    float ef = ta.ema(c, len)
    float es = ta.ema(c, len * @SLOWX@)
    float ml = ef - ta.ema(c, len * 2 + 1)
    float mac = ml - ta.ema(ml, @MACDLEN@)
@EXTRA@    bool event = @SIGNAL@
    bool allowA = @FILTER_A@
    bool allowB = @FILTER_B@
    bool filterOK = allowA and allowB
    int count = ta.barssince(use and (bar_index == 0 or not use[1]))
    [use and count >= 96 and a > 0 and event and filterOK, a, time_close]

[event, atr, stamp] = request.security(syminfo.tickerid, "@FRAME@", signalOnFrame(),
     gaps=barmerge.gaps_on, lookahead=barmerge.lookahead_off)
bool boundary = research and (time_close == b0 or time_close == b1 or time_close == b2 or time_close == b3 or time_close == b4)
bool inWindow = not research or (time >= b0 and time_close < b4)

if barstate.isconfirmed
    if boundary and strategy.position_size != 0
        strategy.cancel("ATR")
        strategy.close("Position", immediately=true)
    else if strategy.position_size != 0 and strategy.opentrades > 0
        int age = bar_index - strategy.opentrades.entry_bar_index(strategy.opentrades - 1) + 1
        if age >= hold15
            strategy.cancel("ATR")
            strategy.close("Position")
    else if inWindow and not boundary and event and stamp == time_close and volume > 0
        int stopTicks = math.max(1, int(math.round(atr * @STOP@ / syminfo.mintick)))
        int targetTicks = math.max(1, int(math.round(atr * @TARGET@ / syminfo.mintick)))
        if side == 1
            strategy.entry("Position", strategy.long)
        else
            strategy.entry("Position", strategy.short)
        strategy.exit("ATR", from_entry="Position", loss=stopTicks, profit=targetTicks)
`

func pine(f finding, b boundaries) string {
	if f.AvailableFrom > b[0] {
		b[0] = f.AvailableFrom
	}
	e := f.Cfg.Entry
	filter := filters[e.Filter]
	spec := families[e.Family]
	level := spec.Levels[e.Level]
	emaX, macLen := 3, 8
	if spec.Key == "ema_cross" || spec.Key == "ema_pullback" {
		emaX = int(level)
	}
	if spec.Key == "macd_cross" {
		macLen = int(level)
	}
	ticks := 1
	if f.Tick > 0 && f.ReferencePrice > 0 {
		ticks = int(min(10000, max(1, math.Round(f.MedianSlip*f.ReferencePrice/f.Tick))))
	}
	r := strings.NewReplacer(
		"@TITLE@", fmt.Sprintf("Atlas %s %dm %s", f.Symbol, f.Frame, spec.Key),
		"@SYMBOL@", f.Symbol, "@FRAME@", strconv.Itoa(f.Frame), "@SLIP@", strconv.Itoa(ticks),
		"@B0@", strconv.FormatInt(b[0], 10), "@B1@", strconv.FormatInt(b[1], 10),
		"@B2@", strconv.FormatInt(b[2], 10), "@B3@", strconv.FormatInt(b[3], 10), "@B4@", strconv.FormatInt(b[4], 10),
		"@SIDE@", strconv.Itoa(f.Side), "@LENGTH@", strconv.Itoa(spec.Periods[e.Period]),
		"@HOLD@", strconv.Itoa(holds[f.Cfg.Hold]*f.Frame/baseMinutes),
		"@SLOWX@", strconv.Itoa(emaX), "@MACDLEN@", strconv.Itoa(macLen),
		"@SIGNAL@", pineSignal(f.Cfg), "@EXTRA@", pineExtra(spec.Key),
		"@FILTER_A@", pineTerm(filter.first), "@FILTER_B@", pineTerm(filter.second),
		"@STOP@", number(stops[f.Cfg.Stop]), "@TARGET@", number(targets[f.Cfg.Target]))
	return r.Replace(pineTemplate)
}

func pineName(f finding) string {
	direction := "LONG"
	if f.Side < 0 {
		direction = "SHORT"
	}
	return fmt.Sprintf("%s_%dm_%s_%s.pine", f.Symbol, f.Frame, direction, f.ID)
}
