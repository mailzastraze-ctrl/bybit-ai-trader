package main

import (
	"encoding/json"
	"math"
	"math/rand"
	"os"
	"testing"
)

// synthetic 15m market: a random walk with volatility and turnover regimes
func synthetic(n int, seed int64) *marketData {
	rng := rand.New(rand.NewSource(seed))
	start := int64(1700006400000) // 2023-11-15 00:00 UTC
	m := &marketData{Symbol: "TESTUSDT", Tick: 0.001, FundingMinutes: 480}
	p, vol := 100.0, 0.004
	for i := range n {
		if i%500 == 0 {
			vol = 0.002 + 0.006*rng.Float64()
		}
		o := p
		c := o * math.Exp(vol*rng.NormFloat64())
		h := max(o, c) * (1 + vol*math.Abs(rng.NormFloat64())/2)
		l := min(o, c) * (1 - vol*math.Abs(rng.NormFloat64())/2)
		v := 1000 * math.Exp(rng.NormFloat64())
		t := start + int64(i)*barMS
		m.Prices = append(m.Prices, candle{T: t, O: o, H: h, L: l, C: c, V: v, Q: v * (h + l + c) / 3 * (1 + 0.01*rng.NormFloat64())})
		m.Marks = append(m.Marks, candle{T: t, O: o, H: h, L: l, C: c})
		if t%(8*hourMS) == 0 {
			m.Rates = append(m.Rates, funding{T: t, Rate: 0.0001 * rng.NormFloat64()})
		}
		p = c
	}
	end := m.Prices[n-1].T + barMS
	m.Window = boundaries{start, end, end, end, end}
	m.AvailableFrom = start
	return m
}

func TestExamineFullSynthetic(t *testing.T) {
	m := synthetic(96*600, 7)
	specs := []examSpec{
		{Symbol: "TESTUSDT", ID: "sol", Config: config{Frame: 45, Entry: entry{Family: 18, Period: 2, Level: 4, Side: -1, Filter: 68}, Stop: 11, Target: 6, Hold: 4}},
		{Symbol: "TESTUSDT", ID: "mnt", Config: config{Frame: 45, Entry: entry{Family: 5, Period: 3, Level: 8, Side: -1, Filter: 139}, Stop: 3, Target: 7, Hold: 7}},
	}
	dump := map[string]any{}
	for _, s := range specs {
		r := examineFull(m, s)
		if len(r.Blocks) < 6 || r.Full.Trades == 0 || len(r.Signals) == 0 {
			t.Fatalf("%s: blocks %d trades %d signals %d", s.ID, len(r.Blocks), r.Full.Trades, len(r.Signals))
		}
		if len(r.AtlasYear) != 4 {
			t.Fatalf("atlas year %d", len(r.AtlasYear))
		}
		dump[s.ID] = r.Signals
	}
	if path := os.Getenv("ATLAS_SYNTH_DUMP"); path != "" {
		p := plainCandles{Symbol: m.Symbol, Tick: m.Tick}
		for _, c := range m.Prices {
			p.T = append(p.T, c.T)
			p.O, p.H, p.L, p.C, p.V, p.Q = append(p.O, c.O), append(p.H, c.H), append(p.L, c.L), append(p.C, c.C), append(p.V, c.V), append(p.Q, c.Q)
		}
		raw, _ := json.Marshal(map[string]any{"candles": p, "signals": dump})
		if err := os.WriteFile(path, raw, 0o644); err != nil {
			t.Fatal(err)
		}
	}
}
