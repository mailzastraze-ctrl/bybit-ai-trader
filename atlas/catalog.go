package main

import (
	"fmt"
	"slices"
)

func variedFamilies(base []family) []family {
	for i := range base {
		var periods []int
		var levels []float64
		switch base[i].Key {
		case "rsi_revert", "rsi_impulse":
			periods = []int{3, 4, 6, 8, 11, 16, 21, 34, 42, 55, 68}
			if base[i].Key == "rsi_revert" {
				levels = []float64{14, 21, 27, 33, 39, 45}
			} else {
				levels = []float64{51, 57, 63, 69, 75, 78}
			}
		case "channel", "false_break":
			periods = []int{4, 7, 10, 16, 24, 30, 46, 64, 72, 90, 112, 128}
			levels = []float64{.03, .11, .23, .42, .55}
		case "squeeze":
			periods = []int{4, 8, 12, 18, 28, 42, 64, 80, 96}
			levels = []float64{.64, .78, .90, 1.02, 1.18}
		case "ema_cross", "ema_pullback", "macd_cross":
			periods = []int{3, 5, 8, 11, 14, 20, 24, 33, 42, 54, 70}
			if base[i].Key == "macd_cross" {
				levels = []float64{2, 4, 6, 10, 15, 19}
			} else {
				levels = []float64{5, 6, 7, 8}
			}
		case "z_revert":
			periods = []int{6, 8, 12, 14, 18, 25, 36, 48, 72, 96, 128}
			levels = []float64{.75, 1.15, 1.52, 1.90, 2.25, 2.65, 3}
		case "roc_impulse":
			periods = []int{2, 4, 6, 10, 16, 25, 38, 60, 72, 96}
			levels = []float64{.10, .25, .46, .80, 1.25, 1.9, 2.4}
		}
		for _, p := range periods {
			if !slices.Contains(base[i].Periods, p) {
				base[i].Periods = append(base[i].Periods, p)
			}
		}
		for _, l := range levels {
			if !slices.Contains(base[i].Levels, l) {
				base[i].Levels = append(base[i].Levels, l)
			}
		}
	}
	short := []int{4, 6, 8, 10, 12, 15, 18, 22, 27, 34, 42, 52, 65, 80, 96, 120}
	mid := []int{6, 9, 12, 16, 21, 28, 36, 45, 56, 70, 84, 100, 120, 144}
	return append(base,
		family{"stoch_revert", "Возврат стохастика", short, []float64{10, 15, 20, 25, 30, 35, 40, 45}},
		family{"stoch_break", "Импульс стохастика", short, []float64{52, 56, 60, 64, 68, 72, 77, 82, 87}},
		family{"z_break", "Пробой полос Боллинджера", mid, []float64{.55, .8, 1, 1.2, 1.45, 1.7, 2, 2.3, 2.6, 3}},
		family{"cci_revert", "Возврат CCI", short, []float64{45, 65, 85, 100, 125, 150, 180, 220}},
		family{"cci_break", "Импульс CCI", short, []float64{25, 45, 65, 85, 100, 125, 150, 180, 220}},
		family{"keltner", "Пробой канала Кельтнера", mid, []float64{.4, .6, .8, 1, 1.25, 1.5, 1.75, 2, 2.4, 2.8, 3.2}},
		family{"vwap", "Пробой скользящей VWAP", mid, []float64{0, .15, .30, .45, .65, .85, 1.1, 1.4, 1.8}},
		family{"trix", "Импульс тройной EMA", short, []float64{0, .015, .03, .055, .085, .13, .19, .28, .4}},
		family{"efficiency", "Импульс эффективности Кауфмана", short, []float64{.15, .22, .30, .38, .46, .54, .62, .70, .80}},
		family{"cmf", "Денежный поток Чайкина", mid, []float64{0, .03, .06, .09, .13, .17, .22, .28, .35}},
		family{"mfi_revert", "Возврат MFI", short, []float64{12, 17, 22, 27, 32, 37, 42, 46}},
		family{"mfi_break", "Импульс MFI", short, []float64{51, 55, 59, 64, 69, 74, 79, 84, 89}},
		family{"wick", "Отбой по тени свечи", mid, []float64{.32, .38, .44, .50, .56, .62, .68, .74}},
		family{"dmi", "Пересечение DMI с ADX", short, []float64{12, 15, 18, 21, 24, 27, 30, 34, 39}},
	)
}

type filterTerm struct {
	kind string
	n    int
	cut  float64
}

type filterRule struct{ first, second filterTerm }

func buildFilters() []filterRule {
	out := []filterRule{
		{},
		{first: filterTerm{"trend", 96, 1}},
		{first: filterTerm{"trend", 96, -1}},
		{first: filterTerm{"vol_high", 48, 1.05}},
		{first: filterTerm{"vol_low", 48, .95}},
		{first: filterTerm{"flow_high", 20, 1.15}},
	}
	add := func(term filterTerm) { out = append(out, filterRule{first: term}) }
	for _, n := range []int{18, 28, 40, 54, 72, 120, 160, 210} {
		add(filterTerm{"trend", n, 1})
		add(filterTerm{"trend", n, -1})
	}
	for _, n := range []int{24, 40, 64, 96} {
		for _, cut := range []float64{1.04, 1.14, 1.28} {
			add(filterTerm{"vol_high", n, cut})
		}
		for _, cut := range []float64{.76, .87, .96} {
			add(filterTerm{"vol_low", n, cut})
		}
	}
	for _, n := range []int{12, 24, 40, 64} {
		for _, cut := range []float64{1.06, 1.20, 1.42, 1.70} {
			add(filterTerm{"flow_high", n, cut})
		}
		for _, cut := range []float64{.65, .85} {
			add(filterTerm{"flow_low", n, cut})
		}
	}
	for _, n := range []int{24, 48, 72, 120} {
		for _, cut := range []float64{.02, .06, .12} {
			add(filterTerm{"slope", n, cut})
		}
	}
	for _, n := range []int{28, 54, 96, 160} {
		for _, polarity := range []float64{1, -1} {
			trend := filterTerm{"trend", n, polarity}
			for _, ref := range []int{24, 48, 96} {
				for _, cut := range []float64{1.06, 1.22} {
					out = append(out, filterRule{trend, filterTerm{"vol_high", ref, cut}})
				}
				for _, cut := range []float64{.84, .94} {
					out = append(out, filterRule{trend, filterTerm{"vol_low", ref, cut}})
				}
			}
			for _, ref := range []int{12, 24, 48} {
				for _, cut := range []float64{1.1, 1.3, 1.6} {
					out = append(out, filterRule{trend, filterTerm{"flow_high", ref, cut}})
				}
			}
		}
	}
	for _, n := range []int{24, 48, 96} {
		for _, b := range []filterTerm{{"vol_high", n, 1.1}, {"vol_low", n, .9}} {
			for _, ref := range []int{20, 40, 64} {
				for _, cut := range []float64{1.1, 1.35, 1.7} {
					out = append(out, filterRule{b, filterTerm{"flow_high", ref, cut}})
				}
			}
		}
	}
	return out
}

var filters = buildFilters()

func (v filterTerm) name() string {
	switch v.kind {
	case "":
		return "Без фильтра"
	case "trend":
		if v.cut > 0 {
			return fmt.Sprintf("По тренду EMA %d", v.n)
		}
		return fmt.Sprintf("Против тренда EMA %d", v.n)
	case "vol_high":
		return fmt.Sprintf("ATR > %.2f × EMA %d", v.cut, v.n)
	case "vol_low":
		return fmt.Sprintf("ATR < %.2f × EMA %d", v.cut, v.n)
	case "flow_high":
		return fmt.Sprintf("Оборот > %.2f × SMA %d", v.cut, v.n)
	case "flow_low":
		return fmt.Sprintf("Оборот < %.2f × SMA %d", v.cut, v.n)
	case "slope":
		return fmt.Sprintf("Наклон EMA %d > %.2f ATR", v.n, v.cut)
	}
	panic("unknown filter")
}

func (f filterRule) name() string {
	if f.second.kind == "" {
		return f.first.name()
	}
	return f.first.name() + " + " + f.second.name()
}

func (f *frameData) filter(term filterTerm, direction int) func(int) bool {
	d := float64(direction)
	switch term.kind {
	case "":
		return func(int) bool { return true }
	case "trend":
		ref := f.trend(term.n)
		return func(i int) bool { return d*term.cut*(f.close[i]-ref[i]) > 0 }
	case "vol_high", "vol_low":
		ref := f.memo("ema_atr", term.n, func() []float64 { return ema(f.atr, term.n) })
		if term.kind == "vol_high" {
			return func(i int) bool { return f.atr[i] > term.cut*ref[i] }
		}
		return func(i int) bool { return f.atr[i] < term.cut*ref[i] }
	case "flow_high", "flow_low":
		ref := f.memo("sma_quote", term.n, func() []float64 { return movingAverage(f.quote, term.n) })
		if term.kind == "flow_high" {
			return func(i int) bool { return f.quote[i] > term.cut*ref[i] }
		}
		return func(i int) bool { return f.quote[i] < term.cut*ref[i] }
	case "slope":
		ref := f.trend(term.n)
		return func(i int) bool { return d*(ref[i]-ref[i-3]) > term.cut*f.atr[i] }
	}
	panic("unknown filter")
}

type signalTemplate struct {
	frame int
	e     entry
}

func buildTemplates() []signalTemplate {
	out := []signalTemplate{}
	for levelSlot := 0; ; levelSlot++ {
		more := false
		for f, spec := range families {
			lens := len(spec.Periods)
			if levelSlot >= lens*len(spec.Levels) {
				continue
			}
			more = true
			// Spread neighboring lengths over different thresholds even in the first pass.
			p := levelSlot % lens
			l := (levelSlot/lens + p) % len(spec.Levels)
			for _, minutes := range frames {
				for _, side := range []int{1, -1} {
					out = append(out, signalTemplate{minutes, entry{Family: f, Period: p, Level: l, Side: side}})
				}
			}
		}
		if !more {
			break
		}
	}
	return out
}

var templates = buildTemplates()

func spaceSize() int { return len(templates) * len(filters) * exitVariants }

func makeTask(cursor, remaining int) task {
	ordinal, offset := cursor/exitVariants, cursor%exitVariants
	base := ordinal % len(templates)
	t := templates[base]
	t.e.Filter = (ordinal/len(templates) + int(mixIndex(uint64(base))%uint64(len(filters)))) % len(filters)
	return task{frame: t.frame, index: ordinal, count: min(remaining, exitVariants-offset), offset: offset, e: t.e}
}

func mixIndex(x uint64) uint64 {
	x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9
	x = (x ^ (x >> 27)) * 0x94d049bb133111eb
	return x ^ (x >> 31)
}
