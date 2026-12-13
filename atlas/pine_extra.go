package main

import "fmt"

func pineTerm(t filterTerm) string {
	switch t.kind {
	case "":
		return "true"
	case "trend":
		return fmt.Sprintf("side * %s * (c - ta.ema(c, %d)) > 0", number(t.cut), t.n)
	case "vol_high":
		return fmt.Sprintf("a > %s * ta.ema(a, %d)", number(t.cut), t.n)
	case "vol_low":
		return fmt.Sprintf("a < %s * ta.ema(a, %d)", number(t.cut), t.n)
	case "flow_high":
		return fmt.Sprintf("q > %s * ta.sma(q, %d)", number(t.cut), t.n)
	case "flow_low":
		return fmt.Sprintf("q < %s * ta.sma(q, %d)", number(t.cut), t.n)
	case "slope":
		return fmt.Sprintf("side * (ta.ema(c, %d) - ta.ema(c, %d)[3]) > %s * a", t.n, t.n, number(t.cut))
	}
	panic("unknown filter")
}

func pineExtra(key string) string {
	switch key {
	case "stoch_revert", "stoch_break":
		return `    float stoH = ta.highest(h, len)
    float stoL = ta.lowest(l, len)
    float osc = ta.sma(stoH > stoL ? 100 * (c - stoL) / (stoH - stoL) : 50, 3)
`
	case "cci_revert", "cci_break":
		return `    float osc = ta.cci((h + l + c) / 3, len)
`
	case "vwap":
		return `    float traded = use ? volume : na
    float weight = math.sum(traded, len)
    float anchored = weight > 0 ? math.sum(((h + l + c) / 3) * traded, len) / weight : na
`
	case "trix":
		return `    float triple = ta.ema(ta.ema(ta.ema(c, len), len), len)
    float osc = triple / triple[1] - 1
`
	case "efficiency":
		return `    float motion = math.sum(math.abs(ta.change(c)), len)
    float osc = motion > 0 ? (c - c[len]) / motion : 0
`
	case "cmf":
		return `    float traded = use ? volume : na
    float weight = math.sum(traded, len)
    float flow = h > l ? ((c - l) - (h - c)) / (h - l) * traded : 0
    float osc = weight > 0 ? math.sum(flow, len) / weight : na
`
	case "mfi_revert", "mfi_break":
		return `    float traded = use ? volume : na
    float tp = (h + l + c) / 3
    float change = ta.change(tp)
    float pos = math.sum(na(change) ? na : change > 0 ? tp * traded : 0, len)
    float neg = math.sum(na(change) ? na : change < 0 ? tp * traded : 0, len)
    float osc = pos == 0 and neg == 0 ? 50 : neg <= 0 ? 100 : 100 - 100 / (1 + pos / neg)
`
	case "dmi":
		return `    float upMove = h - h[1]
    float downMove = l[1] - l
    float plus = ta.rma(na(upMove) ? na : upMove > 0 and upMove > downMove ? upMove : 0, len)
    float minus = ta.rma(na(downMove) ? na : downMove > 0 and downMove > upMove ? downMove : 0, len)
    float meanTR = ta.rma(tr, len)
    float osc = meanTR == 0 ? 0 : 100 * (plus - minus) / meanTR
    float strength = ta.rma(plus + minus == 0 ? 0 : 100 * math.abs(plus - minus) / (plus + minus), len)
`
	case "wick":
		return `    float origin = use ? open : na
`
	}
	return ""
}
