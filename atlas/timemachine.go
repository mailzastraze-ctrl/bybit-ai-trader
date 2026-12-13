package main

// The time machine (owner, 13.12.2026: «стратегии которые работают последний год тоже интересны … тут нужен какой-то
// баланс»). Atlas is run as of past dates on the year before each date only (its own search, Walk-Forward and Q4 exam,
// unchanged), and every configuration it would have handed over is then traded forward from that date on the real
// candles that followed: 3 months, 6 months, up to today. The same is done for random configurations of the same
// catalogue, so «Atlas' choice» can be compared with «no choice». No look-ahead: a date's search sees only its year.

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"math/rand"
	"os"
	"strings"
	"time"
)

type tmForward struct {
	M3  *examWindow `json:"m3"`
	M6  *examWindow `json:"m6"`
	Now *examWindow `json:"now"`
}

type tmPick struct {
	ID      string     `json:"id"`
	Rule    ruleReport `json:"rule"`
	Config  config     `json:"config"`
	Passed  bool       `json:"passed"`
	Year    metrics    `json:"year"`
	Q4      metrics    `json:"q4"`
	Forward tmForward  `json:"forward"`
}

type tmRow struct {
	Symbol   string      `json:"symbol"`
	Date     string      `json:"date"`
	Tested   int         `json:"tested"`
	Picks    []tmPick    `json:"picks"`
	Random   []tmForward `json:"random"`
	Coin3m   float64     `json:"coin3m"`
	Error    string      `json:"error,omitempty"`
	Seconds  float64     `json:"seconds"`
	Finalist int         `json:"finalists"`
}

// sliceYear builds Atlas' own snapshot of the year before b[4] out of the whole history.
func sliceYear(full *marketData, b boundaries) (*marketData, error) {
	lo := int((b[0] - full.Prices[0].T) / barMS)
	hi := int((b[4] - full.Prices[0].T) / barMS)
	if lo < 0 || hi > len(full.Prices) {
		return nil, fmt.Errorf("история с %s, нужен год до %s", dateMS(full.Prices[0].T), dateMS(b[4]))
	}
	m := *full
	m.Prices, m.Marks, m.Window, m.AvailableFrom, m.FirstTrade = full.Prices[lo:hi:hi], full.Marks[lo:hi:hi], b, b[0], 0
	m.Rates = nil
	for _, r := range full.Rates {
		if r.T >= b[0]-8*hourMS && r.T <= b[4] {
			m.Rates = append(m.Rates, r)
		}
	}
	return &m, nil
}

type forwardTape struct {
	full   *marketData
	tape   *tape
	frames map[int]*frameData
}

func newForwardTape(full *marketData) *forwardTape {
	return &forwardTape{full: full, tape: newTape(full, 1), frames: map[int]*frameData{}}
}

func (f *forwardTape) run(cfg config, from int64) tmForward {
	fr := f.frames[cfg.Frame]
	if fr == nil {
		fr = makeFrame(f.full.Prices, cfg.Frame)
		f.frames[cfg.Frame] = fr
	}
	signals := fr.signals(cfg.Entry)
	n := len(f.full.Prices)
	at := func(ms int64) int { return int((ms - f.full.Prices[0].T) / barMS) }
	lo := at(from)
	win := func(months int) *examWindow {
		hi := n
		if months > 0 {
			hi = at(monthsBack(from, -months))
			if hi > n {
				return nil
			}
		}
		if hi-lo < barsPerDay {
			return nil
		}
		f.tape.quarter[0], f.tape.quarter[1] = lo, hi
		w := windowOf(f.full, f.tape.replay(signals, cfg, 0, baseline, false), lo, hi)
		return &w
	}
	return tmForward{M3: win(3), M6: win(6), Now: win(0)}
}

func timeMachineMain(datesCSV, symbolsCSV string, budget, workers, randoms int, out string) error {
	symbols, err := parseSymbols(symbolsCSV)
	if err != nil {
		return err
	}
	var dates []time.Time
	for _, s := range strings.Split(datesCSV, ",") {
		d, err := time.Parse("2006-01-02", strings.TrimSpace(s))
		if err != nil {
			return err
		}
		dates = append(dates, d)
	}
	ctx := context.Background()
	api := newBybit()
	now, err := api.open(ctx)
	if err != nil {
		return err
	}
	end := now.UTC().Truncate(24 * time.Hour).UnixMilli()
	rows := []tmRow{}
	for _, sym := range symbols {
		full, _, err := loadFull(ctx, api, sym, end)
		if err != nil {
			rows = append(rows, tmRow{Symbol: sym, Error: err.Error()})
			continue
		}
		ft := newForwardTape(full)
		rng := rand.New(rand.NewSource(int64(len(sym)) * 7919))
		for _, d := range dates {
			started := time.Now()
			b := window(d)
			row := tmRow{Symbol: sym, Date: dateMS(b[4]), Picks: []tmPick{}, Random: []tmForward{}}
			m, err := sliceYear(full, b)
			if err == nil {
				_, err = m.fundingQuality()
			}
			if err != nil {
				row.Error = err.Error()
				rows = append(rows, row)
				continue
			}
			dev, err := develop(ctx, m, budget, workers, func(int) {})
			if err != nil {
				row.Error = err.Error()
				rows = append(rows, row)
				continue
			}
			row.Tested, row.Finalist = dev.Tested, len(dev.Finalists)
			found, err := examine(ctx, m, dev, slotsPerSymbol)
			if err != nil {
				row.Error = err.Error()
				rows = append(rows, row)
				continue
			}
			for _, f := range found {
				row.Picks = append(row.Picks, tmPick{ID: f.ID, Rule: f.Rule, Config: f.Cfg, Passed: f.Passed, Year: f.Annual,
					Q4: f.Quarterly[3], Forward: ft.run(f.Cfg, b[4])})
			}
			for range randoms {
				t := makeTask(rng.Intn(spaceSize()), 1)
				cfg, _ := exitGrid(t, rng.Intn(exitVariants))
				row.Random = append(row.Random, ft.run(cfg, b[4]))
			}
			lo, hi := int((b[4]-full.Prices[0].T)/barMS), int((monthsBack(b[4], -3)-full.Prices[0].T)/barMS)
			if hi <= len(full.Prices) && lo >= 0 && hi > lo {
				row.Coin3m = pct(full.Prices[hi-1].C/full.Prices[lo].O - 1)
			}
			row.Seconds = math.Round(time.Since(started).Seconds())
			rows = append(rows, row)
			fmt.Fprintf(os.Stderr, "%s %s · %d проверок, финалистов %d, находок %d, %.0f с\n", sym, row.Date, row.Tested,
				row.Finalist, len(row.Picks), row.Seconds)
		}
	}
	raw, err := json.Marshal(map[string]any{"engine": buildVersion, "end": dateMS(end), "budget": budget, "rows": rows})
	if err != nil {
		return err
	}
	return os.WriteFile(out, raw, 0o644)
}
