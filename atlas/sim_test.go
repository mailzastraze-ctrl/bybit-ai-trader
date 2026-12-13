package main

import (
	"context"
	"math"
	"math/rand/v2"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"
)

func TestFundingDirectionAndSettlementOrder(t *testing.T) {
	p := &tape{c: []candle{{O: 100}, {O: 100}, {O: 100}}, tick: 0.01,
		fundPrefix: []float64{0, 1, 2, 4}, slip: []float64{0, 0, 0}}
	for _, d := range []float64{1, -1} {
		got := p.pnl(0, 2, 100, d, baseline)
		if math.Abs(got.funding-(-d*0.03)) > 1e-12 || math.Abs(got.net-(-d*0.03-0.0011)) > 1e-12 {
			t.Fatalf("side %g: got %+v", d, got)
		}
	}
}

func TestExecutionPriorityAndCosts(t *testing.T) {
	cfg := config{Frame: 15, Entry: entry{Side: 1}, Stop: 0, Target: 0, Hold: 0}
	makePrices := func(gap bool) *tape {
		c := make([]candle, 384)
		for i := range c {
			c[i] = candle{O: 100, H: 100.2, L: 99.8, C: 100, V: 1, Q: 100}
		}
		c[3] = candle{O: 100, H: 104, L: 98, C: 100, V: 1, Q: 100}
		if gap {
			c[3].O = 102
		}
		return &tape{c: c, tick: 0.1, quarter: [5]int{0, 96, 192, 288, 384}, fundPrefix: make([]float64, 385), slip: make([]float64, 384)}
	}
	for _, gap := range []bool{false, true} {
		p := makePrices(gap)
		in := []signal{{at: 2, atr: 2}}
		wantPositive := gap
		r := p.replay(in, cfg, 0, baseline, true)
		f := fastReplay(p.prepare(makeIndex(p.c), in, 1, 1)[0], cfg)
		if (r.stats.equity > 1) != wantPositive || r.stats.trades != 1 || f.equity != r.stats.equity {
			t.Fatalf("gap %v: audit %+v, fast %+v", gap, r.stats, f)
		}
		if r.daily[1] != r.stats.equity || r.fees <= 2*0.0005 {
			t.Fatalf("unexpected daily PnL or fees %+v", r)
		}
	}
}

func fixture() *marketData {
	rng := rand.New(rand.NewPCG(17, 41))
	const length = 16 * 96
	m := &marketData{Symbol: "ATLASUSDT", Tick: .01}
	for i := range m.Window {
		m.Window[i] = 1700006400000 + int64(i*length)*barMS
	}
	m.Prices = make([]candle, 4*length)
	m.Marks = make([]candle, len(m.Prices))
	last := 100.0
	for i := range m.Prices {
		open := last * (1 + .015*rng.NormFloat64())
		close := open * (1 + .011*rng.NormFloat64())
		high := max(open, close) * (1 + .009*rng.Float64())
		low := min(open, close) * (1 - .009*rng.Float64())
		price := candle{T: m.Window[0] + int64(i)*barMS, O: open, H: high, L: low, C: close, V: 1, Q: 10000 * rng.Float64()}
		m.Prices[i], m.Marks[i] = price, price
		if i%32 == 0 {
			m.Rates = append(m.Rates, funding{T: price.T, Rate: .0003 * rng.NormFloat64()})
		}
		last = close
	}
	return m
}

func TestIndexedAndIndependentReplayMatch(t *testing.T) {
	p := newTape(fixture(), 3)
	tree := makeIndex(p.c)
	rng := rand.New(rand.NewPCG(4, 2))
	for _, minutes := range frames {
		frame := makeFrame(p.c, minutes)
		for i := range families {
			for _, side := range []int{1, -1} {
				e := entry{Family: i, Side: side, Period: 1, Level: 1}
				sig := frame.signals(e)
				prepared := p.prepare(tree, sig, side, frame.factor)
				for range 20 {
					c := config{Frame: minutes, Entry: e, Stop: rng.IntN(len(stops)), Target: rng.IntN(len(targets)), Hold: rng.IntN(len(holds))}
					for q := range prepared {
						a := fastReplay(prepared[q], c)
						b := p.replay(sig, c, q, baseline, false).stats
						if a != b {
							t.Fatalf("indexed result differs on %+v Q%d\nfast %+v\naudit %+v", c, q+1, a, b)
						}
					}
				}
			}
		}
	}
}

func TestDevelopmentCannotInspectQuarterFour(t *testing.T) {
	m := fixture()
	before, err := develop(context.Background(), m, 24000, 2, func(int) {})
	if err != nil {
		t.Fatal(err)
	}
	for i, c := range m.Prices {
		if c.T >= m.Window[3] {
			m.Prices[i] = candle{T: c.T, O: 99000, H: 140000, L: 1, C: 90000, V: 1, Q: 500}
		}
	}
	for i, r := range m.Rates {
		if r.T >= m.Window[3] {
			m.Rates[i].Rate = .55
		}
	}
	after, err := develop(context.Background(), m, 24000, 1, func(int) {})
	if err != nil {
		t.Fatal(err)
	}
	before.Workers, after.Workers = 0, 0
	before.Seconds, after.Seconds = 0, 0
	if !reflect.DeepEqual(before, after) {
		t.Fatalf("future or worker count changed selection\n%+v\n%+v", before, after)
	}
}

func TestShortHistoryRunsARealFoldWithoutYearApproval(t *testing.T) {
	m := fixture()
	m.AvailableFrom = m.Window[1] - 3*dayMS
	from := (m.AvailableFrom - m.Window[0]) / barMS
	m.Prices, m.Marks = m.Prices[from:], m.Marks[from:]
	p := newTape(m, 3)
	if p.firstTrain != 1 || p.quarter[1] != 3*96 {
		t.Fatalf("wrong training window %+v", p.quarter)
	}
	c := config{Frame: 15, Entry: entry{Family: 1, Side: 1}, Stop: 2, Target: 3, Hold: 4}
	events := makeFrame(p.c, c.Frame).signals(c.Entry)
	grid := p.prepare(makeIndex(p.c), events, c.Entry.Side, 1)
	if len(grid[0]) != 0 {
		t.Fatal("partial quarter entered the optimization")
	}
	pick := ranked{cfg: c, q: [3]stats{{}, fastReplay(grid[1], c), fastReplay(grid[2], c)}}
	r, err := examine(context.Background(), m, development{
		Finalists: []finalist{{Choice: pick, Folds: [2]ranked{{}, pick}}},
	}, 4)
	if err != nil || len(r) != 1 {
		t.Fatalf("audit: %v %v", r, err)
	}
	f := r[0]
	if f.Passed || !f.Partial || !slices.Contains(f.Reasons, "Для годового допуска нужен полный первый квартал") {
		t.Fatalf("short history qualified: %+v", f)
	}
	if len(f.Folds) != 1 || f.Folds[0].Train != 2 || f.Folds[0].Test != 3 ||
		len(f.Curve) != len(m.Prices)/96+1 || f.AvailableFrom != m.AvailableFrom {
		t.Fatal("short history lost its true dates or walk-forward results")
	}
	if slices.Contains(f.Reasons, "Независимый симулятор выявил расхождение с быстрым расчётом") {
		t.Fatalf("real fold mismatch: %v", f.Reasons)
	}
}

func TestUnavailableSearchDoesNotShowCompletion(t *testing.T) {
	r := &runReport{Budget: budgetPerSymbol, Symbols: []string{"XAUUSDT"}}
	if update := finishedProgress(r); update.Phase != "unavailable" || update.Total != 0 {
		t.Fatalf("zero configs displayed as complete: %+v", update)
	}
}

func TestPineExportEveryFamilyAndDirection(t *testing.T) {
	for i := range families {
		for _, side := range []int{1, -1} {
			for filter := range filters {
				c := config{Frame: 30, Entry: entry{Family: i, Side: side, Period: 2, Level: 1, Filter: filter}, Stop: 0, Target: 0, Hold: 0}
				f := finding{ID: choiceID("BTCUSDT", c), Symbol: "BTCUSDT", Frame: 30, Side: side, Cfg: c, Rule: rules(c), Tick: .1, ReferencePrice: 50000, MedianSlip: .0002}
				value := pine(f, fixtureWindow())
				if strings.Contains(strings.TrimPrefix(value, "//@version=6"), "@") || !strings.HasPrefix(value, "//@version=6") ||
					!strings.Contains(value, "strategy.exit") || !strings.Contains(value, "lookahead_off") ||
					!strings.Contains(value, pineSignal(c)) || !strings.Contains(value, "input.bool(false") {
					t.Fatalf("incomplete Pine source for %+v", c)
				}
				if dir := os.Getenv("ATLAS_PINE_FIXTURES"); dir != "" && (filter == 0 || filter == 5 || filter == len(filters)-1) {
					if err := os.WriteFile(filepath.Join(dir, pineName(f)), []byte(value), 0600); err != nil {
						t.Fatal(err)
					}
				}
			}
		}
	}
}

func fixtureWindow() boundaries {
	return boundaries{1765584000000, 1773360000000, 1781308800000, 1789257600000, 1797120000000}
}

func TestUniqueExitGrid(t *testing.T) {
	for _, minutes := range frames {
		x := task{frame: minutes, index: 17, e: templates[0].e}
		seen := []config{}
		for i := range exitVariants {
			c, _ := exitGrid(x, i)
			if slices.Contains(seen, c) {
				t.Fatal("duplicate executable config")
			}
			seen = append(seen, c)
		}
	}
}
