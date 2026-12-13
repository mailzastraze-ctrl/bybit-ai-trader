package main

import (
	"cmp"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"math/rand/v2"
	"slices"
	"time"
)

const (
	budgetPerSymbol  = 2_097_152
	slotsPerSymbol   = 4
	minQuarterTrades = 24
	minAnnualTrades  = 120
	auditAlpha       = 0.05
)

const significanceFailure = "Устойчивость OOS не подтвердилась блочным тестом с поправкой"

type ranked struct {
	cfg   config
	id    int
	score float64
	q     [3]stats
}

type foldPick struct {
	Item  ranked
	Valid bool
}

type task struct {
	frame, index, count, offset int
	e                           entry
}

type taskResult struct {
	group                            int
	tested, active, eligible, legacy int
	best                             foldPick
	folds                            [2]foldPick
}

type groupResults struct {
	Best  []ranked
	Folds [2]foldPick
}

type development struct {
	Tested            int        `json:"tested"`
	Pruned            int        `json:"pruned"`
	Duplicates        int        `json:"duplicates"`
	LegacySkipped     int        `json:"legacySkipped"`
	Covered           int        `json:"covered"`
	Space             int        `json:"space"`
	Active            int        `json:"active"`
	Eligible          int        `json:"eligible"`
	WalkForwardGroups int        `json:"walkForwardGroups"`
	Stable            int        `json:"stable"`
	Entries           int        `json:"entries"`
	Workers           int        `json:"workers"`
	Seconds           float64    `json:"seconds"`
	TrainingSHA256    string     `json:"trainingSHA256"`
	Finalists         []finalist `json:"-"`
}

type finalist struct {
	Choice            ranked
	Stable, Neighbors int
	Folds             [2]ranked
}

func better(a, b ranked) bool {
	if a.score == b.score {
		return a.id < b.id
	}
	return a.score > b.score
}

func exitGrid(t task, i int) (config, int) {
	// The stride is coprime with the exit grid size.
	id := ((i+t.offset)*173 + t.index*127 + t.frame*13) % exitVariants
	stop := id % len(stops)
	target := (id / len(stops)) % len(targets)
	hold := id / (len(stops) * len(targets))
	return config{Frame: t.frame, Entry: t.e, Stop: stop, Target: target, Hold: hold}, t.index*exitVariants + id
}

func trainingScore(q []stats) (float64, bool) {
	worst := math.Inf(1)
	for _, s := range q {
		if s.trades < minQuarterTrades || s.equity <= 1 {
			return 0, false
		}
		worst = min(worst, math.Log(s.equity))
	}
	total := combined(q)
	pf := total.pf()
	if total.trades < 30*len(q) || pf < 1.20 {
		return 0, false
	}
	frequency := min(1, float64(total.trades)/float64(90*len(q)))
	score := 0.28*math.Log(min(pf, 4)) + 0.37*math.Log(total.equity) +
		1.8*worst - 0.8*total.drawdown + 0.09*frequency
	return score, finite(score)
}

func foldScore(s stats) (float64, bool) {
	if s.trades < minQuarterTrades || s.equity <= 1 || s.pf() < 1.1 {
		return 0, false
	}
	score := 0.26*math.Log(min(s.pf(), 4)) + 0.35*math.Log(s.equity) - 0.9*s.drawdown +
		0.06*min(1, float64(s.trades)/85)
	return score, finite(score)
}

func walkForwardPass(g *groupResults, first int) bool {
	for q := first; q < len(g.Folds); q++ {
		p := g.Folds[q]
		if !p.Valid || p.Item.q[q+1].equity <= 1 || p.Item.q[q+1].trades < minQuarterTrades/2 {
			return false
		}
	}
	return true
}

func adjacent[T cmp.Ordered](values []T, at int) [2]int {
	lower, higher := -1, -1
	for i, v := range values {
		if v < values[at] && (lower == -1 || v > values[lower]) {
			lower = i
		}
		if v > values[at] && (higher == -1 || v < values[higher]) {
			higher = i
		}
	}
	return [2]int{lower, higher}
}

func neighborConfigs(c config) []config {
	out := make([]config, 0, 10)
	f := families[c.Entry.Family]
	for _, period := range adjacent(f.Periods, c.Entry.Period) {
		if period >= 0 {
			v := c
			v.Entry.Period = period
			out = append(out, v)
		}
	}
	for _, level := range adjacent(f.Levels, c.Entry.Level) {
		if level >= 0 {
			v := c
			v.Entry.Level = level
			out = append(out, v)
		}
	}
	for _, stop := range adjacent(stops[:], c.Stop) {
		if stop >= 0 {
			v := c
			v.Stop = stop
			out = append(out, v)
		}
	}
	for _, target := range adjacent(targets[:], c.Target) {
		if target >= 0 {
			v := c
			v.Target = target
			out = append(out, v)
		}
	}
	for _, limit := range adjacent(holds[:], c.Hold) {
		if limit >= 0 {
			v := c
			v.Hold = limit
			out = append(out, v)
		}
	}
	return out
}

func stability(p *tape, f *frameData, c config) (int, int) {
	neighbors := neighborConfigs(c)
	passed := 0
	for _, v := range neighbors {
		signals := f.signals(v.Entry)
		var q [3]stats
		ok := true
		for i := p.firstTrain; i < len(q); i++ {
			q[i] = p.replay(signals, v, i, baseline, false).stats
			if q[i].equity <= 1 || q[i].trades < minQuarterTrades-4 {
				ok = false
				break
			}
		}
		if ok && combined(q[p.firstTrain:]).pf() >= 1.10 {
			passed++
		}
	}
	return passed, len(neighbors)
}

func trainingDigest(m *marketData, n int) string {
	rates := make([]funding, 0, len(m.Rates))
	for _, v := range m.Rates {
		if v.T < m.Window[3] {
			rates = append(rates, v)
		}
	}
	record := struct {
		Tick          float64
		Symbol        string
		T             []int64
		AvailableFrom int64
		Prices, Marks []candle
		Rates         []funding
	}{m.Tick, m.Symbol, m.Window[:4], m.start(), m.Prices[:n], m.Marks[:n], rates}
	raw, _ := json.Marshal(record)
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

type metrics struct {
	Trades   int     `json:"trades"`
	Rate     float64 `json:"rate"`
	WinRate  float64 `json:"winRate"`
	PF       float64 `json:"pf"`
	Return   float64 `json:"return"`
	Drawdown float64 `json:"drawdown"`
}

func toMetrics(s stats, months float64) metrics {
	win := 0.0
	if s.trades > 0 {
		win = float64(s.wins) / float64(s.trades)
	}
	return metrics{s.trades, float64(s.trades) / months, win, s.pf(), s.equity - 1, s.drawdown}
}

type ruleReport struct {
	Family    string  `json:"family"`
	Filter    string  `json:"filter"`
	Length    int     `json:"length"`
	Level     float64 `json:"level"`
	StopATR   float64 `json:"stopATR"`
	TargetATR float64 `json:"targetATR"`
	MaxBars   int     `json:"maxBars"`
}

func rules(c config) ruleReport {
	e := c.Entry
	f := families[e.Family]
	return ruleReport{f.Name, filters[e.Filter].name(), f.Periods[e.Period], f.Levels[e.Level], stops[c.Stop], targets[c.Target], holds[c.Hold]}
}

type foldReport struct {
	Train  int        `json:"train"`
	Test   int        `json:"test"`
	Rule   ruleReport `json:"rule"`
	Cfg    config     `json:"config"`
	Result metrics    `json:"result"`
}

type finding struct {
	ID             string       `json:"id"`
	Symbol         string       `json:"symbol"`
	Frame          int          `json:"frame"`
	Side           int          `json:"side"`
	Rule           ruleReport   `json:"rule"`
	Cfg            config       `json:"config"`
	Passed         bool         `json:"passed"`
	Outcome        string       `json:"outcome"`
	AuditSlots     int          `json:"auditSlots,omitempty"`
	Preview        bool         `json:"preview"`
	Through        int64        `json:"through,omitempty"`
	Reasons        []string     `json:"reasons"`
	Annual         metrics      `json:"annual"`
	Quarterly      [4]metrics   `json:"quarters"`
	Folds          []foldReport `json:"folds"`
	AvailableFrom  int64        `json:"availableFrom"`
	Partial        bool         `json:"partial"`
	Stable         int          `json:"stable"`
	Neighbors      int          `json:"neighbors"`
	Stress         metrics      `json:"stress"`
	PositiveMonths int          `json:"positiveMonths"`
	P              float64      `json:"p"`
	AdjustedP      float64      `json:"adjustedP"`
	Fees           float64      `json:"fees"`
	Slippage       float64      `json:"slippage"`
	Funding        float64      `json:"funding"`
	Curve          []float64    `json:"curve"`
	Q4Curve        []float64    `json:"q4Curve,omitempty"`
	Tick           float64      `json:"tick"`
	MedianSlip     float64      `json:"medianSlip"`
	ReferencePrice float64      `json:"referencePrice"`
}

func (f *finding) describeOutcome(slots int) {
	switch {
	case f.Preview:
		f.Outcome = "training"
		f.AuditSlots = 0
		return
	case f.Passed:
		f.Outcome = "passed"
	case f.Partial:
		f.Outcome = "partial"
	case len(f.Reasons) == 1 && f.Reasons[0] == significanceFailure:
		f.Outcome = "forward"
	default:
		f.Outcome = "failed"
	}
	if slots > 0 {
		f.AuditSlots = slots
	}
}

func bootstrapP(daily []float64, slots int, seed uint64) float64 {
	if len(daily) < 15 {
		return 1
	}
	series := make([]float64, len(daily)-1)
	observed := math.Log(max(1e-12, daily[len(daily)-1]) / max(1e-12, daily[0]))
	if observed <= 0 {
		return 1
	}
	mean := observed / float64(len(series))
	for i := range series {
		series[i] = math.Log(max(1e-12, daily[i+1])/max(1e-12, daily[i])) - mean
	}
	const width = 7
	rng := rand.New(rand.NewPCG(seed, seed^0x9e3779b97f4a7c15))
	reps := max(5999, 40*slots)
	exceed := 1
	for range reps {
		total := 0.0
		for offset := 0; offset < len(series); offset += width {
			at := rng.IntN(len(series))
			for k := range min(width, len(series)-offset) {
				total += series[(at+k)%len(series)]
			}
		}
		if total >= observed {
			exceed++
		}
	}
	return float64(exceed) / float64(reps+1)
}

func positiveMonths(daily []float64, start, end int64) int {
	n := 0
	last := 0
	asOf := time.UnixMilli(end).UTC()
	for i := 1; i <= 3; i++ {
		m := time.Date(asOf.Year(), asOf.Month()-time.Month(3-i), 1, 0, 0, 0, 0, time.UTC)
		dd := min(asOf.Day(), m.AddDate(0, 1, -1).Day())
		next := int((m.AddDate(0, 0, dd-1).UnixMilli() - start) / dayMS)
		if next <= last || next >= len(daily) {
			continue
		}
		if daily[next] > daily[last] {
			n++
		}
		last = next
	}
	return n
}

func choiceID(symbol string, c config) string {
	raw, _ := json.Marshal(c)
	sum := sha256.Sum256(append([]byte(symbol), raw...))
	return hex.EncodeToString(sum[:7])
}

func examine(ctx context.Context, m *marketData, d development, slots int) ([]finding, error) {
	return findingsFor(ctx, m, d, slots, true)
}

func findingsFor(ctx context.Context, m *marketData, d development, slots int, independent bool) ([]finding, error) {
	train := newTape(m, 3)
	p, limit := train, 3
	if independent {
		p, limit = newTape(m, 4), 4
	}
	prepared := make(map[int]*frameData)
	research := make(map[int]*frameData)
	var findings []finding
	for _, v := range d.Finalists {
		if ctx.Err() != nil {
			return findings, ctx.Err()
		}
		c := v.Choice.cfg
		f := prepared[c.Frame]
		if f == nil {
			f = makeFrame(p.c, c.Frame)
			prepared[c.Frame] = f
		}
		fit := research[c.Frame]
		if fit == nil {
			fit = makeFrame(train.c, c.Frame)
			research[c.Frame] = fit
		}
		fnd := finding{ID: choiceID(m.Symbol, c), Symbol: m.Symbol, Frame: c.Frame, Side: c.Entry.Side,
			Cfg: c, Rule: rules(c), Stable: v.Stable, Neighbors: v.Neighbors, Tick: m.Tick, Curve: []float64{1},
			Reasons: []string{}, AvailableFrom: m.start(), Partial: p.firstTrain > 0, Preview: !independent, Through: m.Window[limit]}
		if !independent {
			fnd.ID += "-fit"
		}
		for q := p.firstTrain; q < len(v.Folds); q++ {
			rolling := v.Folds[q]
			qm := train.replay(fit.signals(rolling.cfg.Entry), rolling.cfg, q+1, baseline, true).stats
			fnd.Folds = append(fnd.Folds, foldReport{Train: q + 1, Test: q + 2, Rule: rules(rolling.cfg), Cfg: rolling.cfg, Result: toMetrics(qm, 3)})
		}
		var q [4]stats
		signals := f.signals(c.Entry)
		equity := 1.0
		matched := true
		var oos []float64
		for i := range limit {
			a := p.replay(signals, c, i, baseline, true)
			q[i] = a.stats
			if i == 3 {
				oos = a.daily
			} else if i >= p.firstTrain {
				expected := v.Choice.q[i]
				if q[i].trades != expected.trades || math.Abs(q[i].equity-expected.equity) > 1e-9 ||
					math.Abs(q[i].gains-expected.gains) > 1e-9 || math.Abs(q[i].losses-expected.losses) > 1e-9 {
					matched = false
				}
			}
			if candles := p.quarter[i+1] - p.quarter[i]; candles > 0 {
				months := 3 * float64(int64(candles)*barMS) / float64(m.Window[i+1]-m.Window[i])
				fnd.Quarterly[i] = toMetrics(q[i], months)
			}
			fnd.Fees += a.fees * equity
			fnd.Slippage += a.slippage * equity
			fnd.Funding += a.funding * equity
			for _, value := range a.daily[1:] {
				fnd.Curve = append(fnd.Curve, equity*value)
			}
			equity *= a.stats.equity
		}
		slips := slices.Clone(p.slip[:p.quarter[3]])
		slices.Sort(slips)
		fnd.MedianSlip = slips[len(slips)/2]
		fnd.ReferencePrice = p.c[p.quarter[3]-1].C
		months := 12 * float64(m.Window[limit]-m.start()) / float64(m.Window[4]-m.Window[0])
		fnd.Annual = toMetrics(combined(q[:limit]), months)
		if !independent {
			fnd.describeOutcome(0)
			findings = append(findings, fnd)
			continue
		}
		fnd.Q4Curve = oos
		fnd.Stress = toMetrics(p.replay(signals, c, 3, stressed, true).stats, 3)
		fnd.PositiveMonths = positiveMonths(oos, m.Window[3], m.Window[4])
		fnd.P = bootstrapP(oos, slots, uint64(v.Choice.id+1))
		fnd.AdjustedP = min(1, fnd.P*float64(slots))
		fail := func(message string) { fnd.Reasons = append(fnd.Reasons, message) }
		if !matched {
			fail("Независимый симулятор выявил расхождение с быстрым расчётом")
		}
		if fnd.Partial {
			fail("Для годового допуска нужен полный первый квартал")
		} else {
			if fnd.Annual.PF < 1.20 {
				fail("Годовой PF ниже 1,20")
			}
			if fnd.Annual.Trades < minAnnualTrades {
				fail("Меньше 120 сделок за год")
			}
		}
		for i := p.firstTrain; i < len(q); i++ {
			s := q[i]
			if s.equity <= 1 {
				fail(fmt.Sprintf("Квартал %d завершился без прибыли", i+1))
			}
			if s.trades < minQuarterTrades {
				fail(fmt.Sprintf("Меньше 24 сделок в квартале %d", i+1))
			}
		}
		if fnd.Quarterly[3].PF < 1.20 {
			fail("PF независимого квартала ниже 1,20")
		}
		if fnd.PositiveMonths < 2 {
			fail("В независимом квартале прибыльны менее двух месяцев")
		}
		if fnd.Stress.Return <= 0 {
			fail("Повышенные издержки сделали последний квартал убыточным")
		}
		if fnd.AdjustedP > auditAlpha {
			fail(significanceFailure)
		}
		fnd.Passed = len(fnd.Reasons) == 0
		fnd.describeOutcome(slots)
		findings = append(findings, fnd)
	}
	return findings, nil
}
