package main

import (
	"container/list"
	"fmt"
	"math"
	"sync"
)

const signalWarmup = 96

var frames = []int{15, 30, 45, 60, 90, 120, 180, 240, 360}

type family struct {
	Key, Name string
	Periods   []int
	Levels    []float64
}

var families = variedFamilies([]family{
	{"rsi_revert", "Возврат RSI", []int{5, 7, 9, 12, 14, 18, 23, 30}, []float64{18, 24, 30, 36, 42}},
	{"rsi_impulse", "Импульс RSI", []int{5, 7, 10, 14, 19, 26}, []float64{54, 60, 66, 72}},
	{"z_revert", "Возврат к средней", []int{10, 16, 22, 30, 42, 60, 84}, []float64{1, 1.35, 1.7, 2.05, 2.4}},
	{"channel", "Пробой канала", []int{8, 12, 18, 26, 38, 56, 80, 96}, []float64{0, 0.07, 0.16, 0.30}},
	{"false_break", "Ложный пробой", []int{6, 9, 14, 21, 32, 50, 75}, []float64{0, 0.07, 0.18, 0.32}},
	{"squeeze", "Пробой после сжатия", []int{6, 10, 15, 23, 34, 50}, []float64{0.72, 0.84, 0.97, 1.08}},
	{"ema_cross", "Пересечение EMA", []int{4, 6, 9, 12, 16, 22, 30}, []float64{2, 3, 4}},
	{"macd_cross", "Пересечение MACD", []int{5, 7, 9, 12, 15, 19, 26}, []float64{3, 5, 8, 12}},
	{"roc_impulse", "Импульс ROC", []int{3, 5, 8, 13, 20, 31, 48}, []float64{0.18, 0.35, 0.65, 1, 1.55}},
	{"ema_pullback", "Возврат к EMA по тренду", []int{6, 9, 13, 18, 25, 35, 48}, []float64{2, 3, 4}},
})

var stops = [...]float64{0.65, 0.9, 1.2, 1.55, 2, 2.6, 3.4, 4.5, 0.5, 0.75, 1.35, 5.7}
var targets = [...]float64{0.9, 1.25, 1.7, 2.25, 3, 4, 5.4, 7, 0.7, 1.05, 2.65, 9}
var holds = [...]int{4, 7, 11, 17, 25, 38, 57, 84, 5, 9, 14, 21, 31, 48, 70, 108}

const exitVariants = len(stops) * len(targets) * len(holds)

type entry struct {
	Family int `json:"family"`
	Period int `json:"periodIndex"`
	Level  int `json:"levelIndex"`
	Side   int `json:"side"`
	Filter int `json:"filter"`
}

type config struct {
	Frame  int   `json:"frame"`
	Entry  entry `json:"entry"`
	Stop   int   `json:"stopIndex"`
	Target int   `json:"targetIndex"`
	Hold   int   `json:"holdIndex"`
}

type indicator struct {
	values []float64
	once   sync.Once
}

type frameData struct {
	factor                                     int
	open, close, high, low, quote, volume, atr []float64
	cache                                      featureCache
}

func makeFrame(c []candle, minutes int) *frameData {
	factor := minutes / 15
	n := len(c) / factor
	f := &frameData{factor: factor, open: make([]float64, n), volume: make([]float64, n), close: make([]float64, n), high: make([]float64, n), low: make([]float64, n), quote: make([]float64, n)}
	tr := make([]float64, n)
	for i := range n {
		block := c[i*factor : (i+1)*factor]
		f.open[i], f.high[i], f.low[i] = block[0].O, block[0].H, block[0].L
		for _, bar := range block {
			f.high[i] = max(f.high[i], bar.H)
			f.low[i] = min(f.low[i], bar.L)
			f.quote[i] += bar.Q
			f.volume[i] += bar.V
		}
		f.close[i] = block[factor-1].C
		tr[i] = f.high[i] - f.low[i]
		if i > 0 {
			tr[i] = max(tr[i], math.Abs(f.high[i]-f.close[i-1]), math.Abs(f.low[i]-f.close[i-1]))
		}
	}
	f.atr = rma(tr, 14)
	return f
}

func emptySeries(n int) []float64 {
	a := make([]float64, n)
	for i := range a {
		a[i] = math.NaN()
	}
	return a
}

func ema(in []float64, n int) []float64 {
	out := emptySeries(len(in))
	prev := math.NaN()
	alpha := 2 / float64(n+1)
	for i, v := range in {
		if !finite(v) {
			continue
		}
		if !finite(prev) {
			prev = v
		} else {
			prev = alpha*v + (1-alpha)*prev
		}
		out[i] = prev
	}
	return out
}

func rma(in []float64, n int) []float64 {
	out := emptySeries(len(in))
	count := 0
	value := 0.0
	alpha := 1 / float64(n)
	for i, v := range in {
		if !finite(v) {
			continue
		}
		if count < n {
			value += v
			count++
			if count < n {
				continue
			}
			value /= float64(n)
		} else {
			value = alpha*v + (1-alpha)*value
		}
		out[i] = value
	}
	return out
}

func rsi(in []float64, n int) []float64 {
	u, d := emptySeries(len(in)), emptySeries(len(in))
	for i := 1; i < len(in); i++ {
		change := in[i] - in[i-1]
		u[i], d[i] = max(0, change), max(0, -change)
	}
	u, d = rma(u, n), rma(d, n)
	for i := range u {
		if u[i] == 0 && d[i] == 0 {
			u[i] = 50
			continue
		}
		if d[i] == 0 {
			u[i] = 100
			continue
		}
		u[i] = 100 - 100/(1+u[i]/d[i])
	}
	return u
}

func movingAverage(in []float64, n int) []float64 {
	out := emptySeries(len(in))
	total := 0.0
	for i, v := range in {
		total += v
		if i >= n {
			total -= in[i-n]
		}
		if i >= n-1 {
			out[i] = total / float64(n)
		}
	}
	return out
}

func zscore(in []float64, n int) []float64 {
	out := emptySeries(len(in))
	mean := movingAverage(in, n)
	for i := n - 1; i < len(in); i++ {
		variance := 0.0
		for _, x := range in[i+1-n : i+1] {
			delta := x - mean[i]
			variance += delta * delta
		}
		out[i] = 0
		if variance > 0 {
			out[i] = (in[i] - mean[i]) / math.Sqrt(variance/float64(n))
		}
	}
	return out
}

func previousExtreme(in []float64, n int, maximum bool) []float64 {
	out := emptySeries(len(in))
	queue := make([]int, len(in))
	first, last := 0, 0
	for i, value := range in {
		if first < last && queue[first] < i-n {
			first++
		}
		if i >= n {
			out[i] = in[queue[first]]
		}
		for first < last {
			tail := in[queue[last-1]]
			if maximum && tail > value || !maximum && tail < value {
				break
			}
			last--
		}
		queue[last] = i
		last++
	}
	return out
}

const featuresPerFrame = 72

type indicatorKey struct {
	name string
	n    int
}
type cacheNode struct {
	key  indicatorKey
	data *indicator
}
type featureCache struct {
	mu    sync.Mutex
	byKey map[indicatorKey]*list.Element
	order list.List
}

func (f *frameData) memo(name string, n int, build func() []float64) []float64 {
	key := indicatorKey{name, n}
	c := &f.cache
	c.mu.Lock()
	item := c.byKey[key]
	if item == nil {
		if c.byKey == nil {
			c.byKey = make(map[indicatorKey]*list.Element)
		}
		item = c.order.PushFront(cacheNode{key, &indicator{}})
		c.byKey[key] = item
		if c.order.Len() > featuresPerFrame {
			last := c.order.Back()
			delete(c.byKey, last.Value.(cacheNode).key)
			c.order.Remove(last)
		}
	} else {
		c.order.MoveToFront(item)
	}
	data := item.Value.(cacheNode).data
	c.mu.Unlock()
	data.once.Do(func() { data.values = build() })
	return data.values
}

func (f *frameData) trend(n int) []float64 {
	return f.memo("ema", n, func() []float64 { return ema(f.close, n) })
}

func (f *frameData) atrReference() []float64 {
	return f.memo("ema_atr", 48, func() []float64 { return ema(f.atr, 48) })
}

func crossAbove(prev, current, cut float64) bool { return prev <= cut && current > cut }
func crossBelow(prev, current, cut float64) bool { return prev >= cut && current < cut }

type signal struct {
	at  int
	atr float64
}

func (f *frameData) signals(e entry) []signal {
	spec := families[e.Family]
	n, level := spec.Periods[e.Period], spec.Levels[e.Level]
	var current, comparison []float64
	var test func(int) bool
	switch spec.Key {
	case "rsi_revert", "rsi_impulse":
		current = f.memo("rsi", n, func() []float64 { return rsi(f.close, n) })
		cut := level
		if e.Side < 0 {
			cut = 100 - cut
		}
		test = func(i int) bool {
			if e.Side > 0 {
				return crossAbove(current[i-1], current[i], cut)
			}
			return crossBelow(current[i-1], current[i], cut)
		}
	case "z_revert":
		current = f.memo("z", n, func() []float64 { return zscore(f.close, n) })
		test = func(i int) bool {
			if e.Side > 0 {
				return crossAbove(current[i-1], current[i], -level)
			}
			return crossBelow(current[i-1], current[i], level)
		}
	case "channel", "false_break", "squeeze":
		upper := e.Side > 0
		if spec.Key == "false_break" {
			upper = !upper
		}
		if upper {
			current = f.memo("highest", n, func() []float64 { return previousExtreme(f.high, n, true) })
		} else {
			current = f.memo("lowest", n, func() []float64 { return previousExtreme(f.low, n, false) })
		}
		buffer := level
		if spec.Key == "squeeze" {
			buffer = 0
			comparison = f.atrReference()
		}
		test = func(i int) bool {
			if spec.Key == "false_break" {
				if e.Side > 0 {
					return f.low[i] < current[i]-buffer*f.atr[i-1] && f.close[i] >= current[i]
				}
				return f.high[i] > current[i]+buffer*f.atr[i-1] && f.close[i] <= current[i]
			}
			if spec.Key == "squeeze" && !(f.atr[i-1] <= level*comparison[i-1]) {
				return false
			}
			d := float64(e.Side)
			return d*(f.close[i-1]-current[i-1]) <= buffer*f.atr[i-2] &&
				d*(f.close[i]-current[i]) > buffer*f.atr[i-1]
		}
	case "ema_cross", "ema_pullback":
		current, comparison = f.trend(n), f.trend(n*int(level))
		d := float64(e.Side)
		test = func(i int) bool {
			if spec.Key == "ema_pullback" {
				return d*(current[i]-comparison[i]) > 0 &&
					d*(f.close[i-1]-current[i-1]) <= 0 && d*(f.close[i]-current[i]) > 0
			}
			return d*(current[i-1]-comparison[i-1]) <= 0 && d*(current[i]-comparison[i]) > 0
		}
	case "macd_cross":
		fast, slow := f.trend(n), f.trend(2*n+1)
		current = f.memo(fmt.Sprintf("macd%d", int(level)), n, func() []float64 {
			delta := make([]float64, len(fast))
			for i := range delta {
				delta[i] = fast[i] - slow[i]
			}
			smooth := ema(delta, int(level))
			for i := range delta {
				delta[i] -= smooth[i]
			}
			return delta
		})
		test = func(i int) bool {
			if e.Side > 0 {
				return crossAbove(current[i-1], current[i], 0)
			}
			return crossBelow(current[i-1], current[i], 0)
		}
	case "roc_impulse":
		cut := level / 100
		d := float64(e.Side)
		roc := f.memo("roc", n, func() []float64 {
			vals := emptySeries(len(f.close))
			for i := n; i < len(vals); i++ {
				vals[i] = f.close[i]/f.close[i-n] - 1
			}
			return vals
		})
		test = func(i int) bool { return crossAbove(d*roc[i-1], d*roc[i], cut) }
	default:
		test = f.extraSignal(spec.Key, n, level, e.Side)
	}
	first := f.filter(filters[e.Filter].first, e.Side)
	second := f.filter(filters[e.Filter].second, e.Side)
	out := make([]signal, 0, len(f.close)/20)
	for i := signalWarmup; i+1 < len(f.close); i++ {
		if f.atr[i] > 0 && test(i) && first(i) && second(i) {
			out = append(out, signal{(i + 1) * f.factor, f.atr[i]})
		}
	}
	return out
}
