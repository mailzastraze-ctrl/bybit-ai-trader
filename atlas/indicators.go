package main

import "math"

func rollingSum(in []float64, n int) []float64 {
	out := emptySeries(len(in))
	sum, valid := 0.0, 0
	for i, v := range in {
		if finite(v) {
			sum += v
			valid++
		}
		if i >= n && finite(in[i-n]) {
			sum -= in[i-n]
			valid--
		}
		if valid == n {
			out[i] = sum
		}
	}
	return out
}

func (f *frameData) typical() []float64 {
	return f.memo("typical", 0, func() []float64 {
		out := make([]float64, len(f.close))
		for i, c := range f.close {
			out[i] = (f.high[i] + f.low[i] + c) / 3
		}
		return out
	})
}

func (f *frameData) stochastic(n int) []float64 {
	h, l := previousExtreme(f.high, n-1, true), previousExtreme(f.low, n-1, false)
	raw := emptySeries(len(f.close))
	for i := n - 1; i < len(raw); i++ {
		hi, lo := max(h[i], f.high[i]), min(l[i], f.low[i])
		raw[i] = 50
		if hi > lo {
			raw[i] = 100 * (f.close[i] - lo) / (hi - lo)
		}
	}
	out := rollingSum(raw, 3)
	for i := range out {
		out[i] /= 3
	}
	return out
}

func (f *frameData) cci(n int) []float64 {
	price := f.typical()
	avg := movingAverage(price, n)
	out := emptySeries(len(price))
	for i := n - 1; i < len(out); i++ {
		dev := 0.0
		for _, v := range price[i+1-n : i+1] {
			dev += math.Abs(v - avg[i])
		}
		out[i] = 0
		if dev > 0 {
			out[i] = (price[i] - avg[i]) / (.015 * dev / float64(n))
		}
	}
	return out
}

func (f *frameData) mfi(n int) []float64 {
	price := f.typical()
	pos, neg := emptySeries(len(price)), emptySeries(len(price))
	for i := 1; i < len(pos); i++ {
		flow := price[i] * f.volume[i]
		pos[i], neg[i] = 0, 0
		switch {
		case price[i] > price[i-1]:
			pos[i] = flow
		case price[i] < price[i-1]:
			neg[i] = flow
		}
	}
	a, b := rollingSum(pos, n), rollingSum(neg, n)
	for i := range a {
		switch {
		case a[i] == 0 && b[i] == 0:
			a[i] = 50
		case b[i] <= 0:
			a[i] = 100
		default:
			a[i] = 100 - 100/(1+a[i]/b[i])
		}
	}
	return a
}

func (f *frameData) vwap(n int) []float64 {
	price := f.typical()
	raw := make([]float64, len(price))
	for i, p := range price {
		raw[i] = p * f.volume[i]
	}
	num, den := rollingSum(raw, n), rollingSum(f.volume, n)
	for i := range num {
		if den[i] > 0 {
			num[i] /= den[i]
		} else {
			num[i] = math.NaN()
		}
	}
	return num
}

func (f *frameData) cmf(n int) []float64 {
	flow := make([]float64, len(f.close))
	for i, c := range f.close {
		band := f.high[i] - f.low[i]
		if band > 0 {
			flow[i] = ((c - f.low[i]) - (f.high[i] - c)) / band * f.volume[i]
		}
	}
	out, vol := rollingSum(flow, n), rollingSum(f.volume, n)
	for i := range out {
		if vol[i] > 0 {
			out[i] /= vol[i]
		} else {
			out[i] = math.NaN()
		}
	}
	return out
}

func (f *frameData) efficiency(n int) []float64 {
	price := f.close
	steps := emptySeries(len(price))
	for i := 1; i < len(steps); i++ {
		steps[i] = math.Abs(price[i] - price[i-1])
	}
	out := rollingSum(steps, n)
	for i := n; i < len(out); i++ {
		if out[i] > 0 {
			out[i] = (price[i] - price[i-n]) / out[i]
		} else {
			out[i] = 0
		}
	}
	return out
}

func (f *frameData) trix(n int) []float64 {
	line := ema(ema(ema(f.close, n), n), n)
	out := emptySeries(len(line))
	for i := 1; i < len(out); i++ {
		out[i] = line[i]/line[i-1] - 1
	}
	return out
}

// dmiPair shares directional movement and true-range smoothing for both outputs.
// The first half is DMI and the second half ADX; callers treat both as immutable.
func (f *frameData) dmiPair(n int) []float64 {
	size := len(f.close)
	up, dn, ranges := emptySeries(size), emptySeries(size), make([]float64, size)
	for i := range size {
		ranges[i] = f.high[i] - f.low[i]
		if i == 0 {
			continue
		}
		a, b := f.high[i]-f.high[i-1], f.low[i-1]-f.low[i]
		up[i], dn[i] = 0, 0
		if a > 0 && a > b {
			up[i] = a
		}
		if b > 0 && b > a {
			dn[i] = b
		}
		ranges[i] = max(ranges[i], math.Abs(f.high[i]-f.close[i-1]), math.Abs(f.low[i]-f.close[i-1]))
	}
	a, b, tr := rma(up, n), rma(dn, n), rma(ranges, n)
	packed := make([]float64, 2*size)
	line, dx := packed[:size], packed[size:]
	for i := range a {
		if tr[i] == 0 {
			line[i] = 0
		} else {
			line[i] = 100 * (a[i] - b[i]) / tr[i]
		}
		sum := a[i] + b[i]
		if sum == 0 {
			dx[i] = 0
		} else {
			dx[i] = 100 * math.Abs(a[i]-b[i]) / sum
		}
	}
	copy(dx, rma(dx, n))
	return packed
}

func (f *frameData) dmi(n int, adx bool) []float64 {
	p := f.dmiPair(n)
	if adx {
		return p[len(f.close):]
	}
	return p[:len(f.close)]
}

func (f *frameData) extraSignal(key string, n int, cut float64, side int) func(int) bool {
	d := float64(side)
	directional := func(values []float64, level float64) func(int) bool {
		return func(i int) bool { return crossAbove(d*values[i-1], d*values[i], level) }
	}
	oscillator := func(values []float64) func(int) bool {
		if side > 0 {
			return func(i int) bool { return crossAbove(values[i-1], values[i], cut) }
		}
		return func(i int) bool { return crossBelow(values[i-1], values[i], 100-cut) }
	}
	switch key {
	case "stoch_revert", "stoch_break":
		return oscillator(f.memo("stoch", n, func() []float64 { return f.stochastic(n) }))
	case "mfi_revert", "mfi_break":
		return oscillator(f.memo("mfi", n, func() []float64 { return f.mfi(n) }))
	case "cci_revert", "cci_break":
		level := cut
		if key == "cci_revert" {
			level = -cut
		}
		return directional(f.memo("cci", n, func() []float64 { return f.cci(n) }), level)
	case "z_break":
		return directional(f.memo("z", n, func() []float64 { return zscore(f.close, n) }), cut)
	case "keltner", "vwap":
		avg := f.trend(n)
		if key == "vwap" {
			avg = f.memo("vwap", n, func() []float64 { return f.vwap(n) })
		}
		return func(i int) bool {
			return d*(f.close[i-1]-avg[i-1]) <= cut*f.atr[i-1] && d*(f.close[i]-avg[i]) > cut*f.atr[i]
		}
	case "trix":
		return directional(f.memo("trix", n, func() []float64 { return f.trix(n) }), cut/100)
	case "efficiency":
		return directional(f.memo("efficiency", n, func() []float64 { return f.efficiency(n) }), cut)
	case "cmf":
		return directional(f.memo("cmf", n, func() []float64 { return f.cmf(n) }), cut)
	case "wick":
		if side > 0 {
			level := f.memo("lowest", n, func() []float64 { return previousExtreme(f.low, n, false) })
			return func(i int) bool {
				return f.low[i] <= level[i] && f.close[i] > f.open[i] &&
					f.open[i]-f.low[i] > cut*(f.high[i]-f.low[i])
			}
		}
		level := f.memo("highest", n, func() []float64 { return previousExtreme(f.high, n, true) })
		return func(i int) bool {
			return f.high[i] >= level[i] && f.close[i] < f.open[i] &&
				f.high[i]-f.open[i] > cut*(f.high[i]-f.low[i])
		}
	case "dmi":
		p := f.memo("dmi-pair", n, func() []float64 { return f.dmiPair(n) })
		line, strength := p[:len(f.close)], p[len(f.close):]
		return func(i int) bool { return strength[i] >= cut && crossAbove(d*line[i-1], d*line[i], 0) }
	}
	panic("unknown signal family")
}
