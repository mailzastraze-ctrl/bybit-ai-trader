package main

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// This file is copied into an isolated checkout of atlas for each revision.
func TestStage2SyntheticDiscovery(t *testing.T) {
	in, out := os.Getenv("STAGE2_FIXTURES"), os.Getenv("STAGE2_OUTPUT")
	if in == "" || out == "" {
		t.Skip("benchmark input and output are required")
	}
	read := func(name string) []byte {
		data, err := os.ReadFile(filepath.Join(in, name))
		if err != nil {
			t.Fatal(err)
		}
		return data
	}
	var cases []struct {
		Key, Symbol string
		Tick        float64
	}
	if err := json.Unmarshal(read("cases.json"), &cases); err != nil {
		t.Fatal(err)
	}
	type result struct {
		Key         string           `json:"key"`
		Tested      int              `json:"tested"`
		Families    int              `json:"families"`
		Planned     int              `json:"planned"`
		Pruned      int              `json:"pruned"`
		Discoveries []map[string]any `json:"discoveries"`
		Digest      string           `json:"digest"`
		MS          float64          `json:"ms"`
	}
	scan := func(key, symbol string, tick float64) result {
		raw := read(key + ".f64")
		all := len(raw) / 56
		n := all * 3 / 4
		bars := make([]candle, n)
		for i := range bars {
			v := func(j int) float64 {
				return math.Float64frombits(binary.LittleEndian.Uint64(raw[56*i+8*j:]))
			}
			bars[i] = candle{T: int64(v(0)), O: v(1), H: v(2), L: v(3), C: v(4), V: v(5), Q: v(6)}
		}
		window := boundaries{}
		for i := range window {
			window[i] = bars[0].T + int64(i*(all/4))*barMS
		}
		m := &marketData{Symbol: symbol, Window: window, AvailableFrom: window[0], Tick: tick, Prices: bars, Marks: bars}
		begin := time.Now()
		u := makeSearch(m, 1)
		family := make(map[int]bool)
		hash := sha256.New()
		var scratch [3][]preparedSignal
		const entries, exits = 96, 48
		r := result{Key: key, Discoveries: []map[string]any{}, Planned: entries * exits}
		for i := range entries {
			// Evenly spaced entry templates over the existing shuffled catalogue.
			item := makeTask(i*len(templates)/entries*exitVariants, exits)
			plan := u.plan(item)
			family[item.e.Family] = true
			if plan.empty {
				r.Pruned += exits
				continue
			}
			var evaluation taskResult
			evaluation, scratch = u.evaluate(plan, scratch)
			u.state.retain(evaluation)
			fmt.Fprintf(hash, "%d %d %d %d %v %v\n", evaluation.group, evaluation.tested, evaluation.active,
				evaluation.eligible, evaluation.best, evaluation.folds)
		}
		summary := u.shortlist(true)
		for _, pick := range summary.Finalists {
			q := combined(pick.Choice.q[:])
			r.Discoveries = append(r.Discoveries, map[string]any{
				"id": pick.Choice.id, "pf": q.pf(), "trades": q.trades, "growth": math.Log(q.equity),
			})
		}
		r.Tested, r.Families = summary.Tested, len(family)
		r.Digest = fmt.Sprintf("%x", hash.Sum(nil))
		r.MS = float64(time.Since(begin)) / float64(time.Millisecond)
		if r.Tested+r.Pruned != r.Planned {
			t.Fatalf("inconsistent Atlas budget: %+v", r)
		}
		return r
	}
	scan(cases[0].Key, cases[0].Symbol, cases[0].Tick)
	results := make([]result, 0, len(cases))
	for _, c := range cases {
		results = append(results, scan(c.Key, c.Symbol, c.Tick))
	}
	if err := saveJSON(out, results); err != nil {
		t.Fatal(err)
	}
}
