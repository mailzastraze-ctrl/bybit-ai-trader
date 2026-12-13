package main

// Full-history exam of fixed Atlas configurations by the owner's criteria (13.12.2026):
// overall return and stability, the last year, the last 3 months and every 3-month block of the
// whole Bybit history. Atlas itself chooses on the last year only; this exam replays the exact
// configuration with the engine's own signals, fills, costs and funding on everything before it.

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"sync"
	"time"
)

type examSpec struct {
	Symbol string `json:"symbol"`
	ID     string `json:"id"`
	Name   string `json:"name"`
	Config config `json:"config"`
}

type examWindow struct {
	From    string  `json:"from"`
	To      string  `json:"to"`
	Trades  int     `json:"n"`
	Return  float64 `json:"ret"`
	PF      float64 `json:"pf"`
	DD      float64 `json:"dd"`
	Win     float64 `json:"win"`
	Partial bool    `json:"partial,omitempty"`
	Coin    float64 `json:"coin"`
}

type examRule struct {
	FullPF, PositiveShare, YearPF, MaxDD, WorstBlock float64
	MinBlocks                                        int
}

// The same thresholds as research/stability/scorecard.js (rule v2).
var ownerRule = examRule{FullPF: 1.3, PositiveShare: 70, YearPF: 1.2, MaxDD: 35, WorstBlock: -15, MinBlocks: 6}

type examResult struct {
	Symbol                string         `json:"symbol"`
	ID                    string         `json:"id"`
	Name                  string         `json:"name"`
	Rule                  string         `json:"rule"`
	Config                config         `json:"config"`
	First, End            string         `json:"-"`
	From                  string         `json:"from"`
	To                    string         `json:"to"`
	Years                 float64        `json:"years"`
	Full                  examWindow     `json:"full"`
	CAGR                  float64        `json:"cagr"`
	Stress                examWindow     `json:"stress"`
	Year                  *examWindow    `json:"year"`
	Q                     *examWindow    `json:"q"`
	Blocks                []examWindow   `json:"blocks"`
	PositiveBlocks, Whole int            `json:"-"`
	Positive              string         `json:"positive"`
	PositiveShare         float64        `json:"positiveShare"`
	WorstBlock            float64        `json:"worstBlock"`
	Verdict               string         `json:"verdict"`
	Reasons               []string       `json:"reasons"`
	Signals               []int64        `json:"signals,omitempty"`
	AtlasYear             []examWindow   `json:"atlasYear"`
	Gaps                  map[string]int `json:"gaps"`
}

func pct(x float64) float64 { return math.Round(1e4*x) / 100 }

func windowOf(m *marketData, a audit, lo, hi int) examWindow {
	s := a.stats
	w := examWindow{From: dateMS(m.Prices[lo].T), To: dateMS(m.Prices[hi-1].T + barMS), Trades: s.trades,
		Return: pct(s.equity - 1), PF: math.Round(100*s.pf()) / 100, DD: pct(s.drawdown)}
	if s.trades > 0 {
		w.Win = pct(float64(s.wins) / float64(s.trades))
	}
	w.Coin = pct(m.Prices[hi-1].C/m.Prices[lo].O - 1)
	return w
}

// monthsBack returns the UTC midnight months before end, the scorecard's calendar blocks.
func monthsBack(end int64, months int) int64 {
	t := time.UnixMilli(end).UTC()
	return t.AddDate(0, -months, 0).UnixMilli()
}

func examineFull(m *marketData, s examSpec) examResult {
	n := len(m.Prices)
	frame := makeFrame(m.Prices, s.Config.Frame)
	signals := frame.signals(s.Config.Entry)
	tape := newTape(m, 1)
	run := func(lo, hi int, model assumptions) audit {
		tape.quarter[0], tape.quarter[1] = lo, hi
		return tape.replay(signals, s.Config, 0, model, false)
	}
	at := func(ms int64) int { return int((ms - m.Prices[0].T) / barMS) }
	end := m.Prices[n-1].T + barMS
	r := examResult{Symbol: s.Symbol, ID: s.ID, Name: s.Name, Config: s.Config, From: dateMS(m.Prices[0].T), To: dateMS(end),
		Rule: "owner-v2: PF ≥ 1.3, ≥ 70 % кварталов в плюсе, PF за год ≥ 1.2, ≥ 6 кварталов, просадка ≤ 35 %, худший квартал ≥ −15 %"}
	r.Years = float64(n) / barsPerDay / 365.25
	full := run(0, n, baseline)
	r.Full = windowOf(m, full, 0, n)
	r.Stress = windowOf(m, run(0, n, stressed), 0, n)
	if full.stats.equity > 0 && r.Years > 0 {
		r.CAGR = pct(math.Pow(full.stats.equity, 1/r.Years) - 1)
	}
	if lo := at(monthsBack(end, 12)); lo >= 0 {
		w := windowOf(m, run(lo, n, baseline), lo, n)
		r.Year = &w
	}
	if lo := at(monthsBack(end, 3)); lo >= 0 {
		w := windowOf(m, run(lo, n, baseline), lo, n)
		r.Q = &w
	}
	for k := 0; ; k++ {
		hiMS, loMS := monthsBack(end, 3*k), monthsBack(end, 3*k+3)
		hi, lo := at(hiMS), at(loMS)
		if hi <= signalWarmup*s.Config.Frame/baseMinutes {
			break
		}
		partial := lo < signalWarmup*s.Config.Frame/baseMinutes
		lo = max(lo, 0)
		w := windowOf(m, run(lo, hi, baseline), lo, hi)
		w.Partial = partial
		r.Blocks = append(r.Blocks, w)
	}
	for i, j := 0, len(r.Blocks)-1; i < j; i, j = i+1, j-1 {
		r.Blocks[i], r.Blocks[j] = r.Blocks[j], r.Blocks[i]
	}
	r.WorstBlock = math.Inf(1)
	for _, b := range r.Blocks {
		if b.Partial {
			continue
		}
		r.Whole++
		if b.Return > 0 {
			r.PositiveBlocks++
		}
		r.WorstBlock = min(r.WorstBlock, b.Return)
	}
	if r.Whole > 0 {
		r.PositiveShare = math.Round(1000*float64(r.PositiveBlocks)/float64(r.Whole)) / 10
	} else {
		r.WorstBlock = 0
	}
	r.Positive = fmt.Sprintf("%d/%d", r.PositiveBlocks, r.Whole)
	why := []string{}
	if r.Full.PF < ownerRule.FullPF {
		why = append(why, fmt.Sprintf("PF за всю историю %.2f", r.Full.PF))
	}
	if r.PositiveShare < ownerRule.PositiveShare {
		why = append(why, fmt.Sprintf("в плюсе %s кварталов", r.Positive))
	}
	if r.Year != nil && r.Year.PF < ownerRule.YearPF {
		why = append(why, fmt.Sprintf("PF за год %.2f", r.Year.PF))
	}
	if r.Whole < ownerRule.MinBlocks {
		why = append(why, "история короче 1,5 лет")
	}
	if r.Full.DD > ownerRule.MaxDD {
		why = append(why, fmt.Sprintf("просадка %.1f %%", r.Full.DD))
	}
	if r.WorstBlock < ownerRule.WorstBlock {
		why = append(why, fmt.Sprintf("худший квартал %.1f %%", r.WorstBlock))
	}
	r.Reasons = why
	switch {
	case len(why) == 0:
		r.Verdict = "green"
	case len(why) == 1 && r.Full.PF >= 1.15 && r.PositiveShare >= 60:
		r.Verdict = "yellow"
	default:
		r.Verdict = "red"
	}
	for _, sg := range signals {
		r.Signals = append(r.Signals, m.Prices[sg.at].T)
	}
	r.AtlasYear = atlasYear(m, s, end)
	return r
}

// atlasYear repeats Atlas' own year exactly (data from the window start, its warm-up, its four quarters each
// replayed alone), so the harness can be checked against the engine's report.
func atlasYear(m *marketData, s examSpec, end int64) []examWindow {
	b := window(time.UnixMilli(end))
	lo := int((b[0] - m.Prices[0].T) / barMS)
	if lo < 0 || b[4] != end {
		return nil
	}
	sub := *m
	sub.Prices, sub.Marks, sub.Window, sub.AvailableFrom = m.Prices[lo:], m.Marks[lo:], b, b[0]
	frame := makeFrame(sub.Prices, s.Config.Frame)
	signals := frame.signals(s.Config.Entry)
	tape := newTape(&sub, 4)
	out := []examWindow{}
	for q := range 4 {
		a := tape.replay(signals, s.Config, q, baseline, false)
		out = append(out, windowOf(&sub, a, tape.quarter[q], tape.quarter[q+1]))
	}
	return out
}

// ---------------------------------------------------------------- full history

// historyFrom (UTC midnight, ms) limits the history loaded (-tm-from): the 1-minute pilot needs only the years it tests.
var historyFrom int64

// lenientPage is candlePage that skips a malformed candle (Bybit has a few in old history, e.g. XRP 10.06.2021) –
// the exam treats it as a gap – and waits out a rate limit instead of giving up.
func (a *bybit) lenientPage(ctx context.Context, symbol, path string, first, end int64) ([]candle, int, error) {
	q := symbolQuery(symbol)
	q.Set("interval", strconv.Itoa(baseMinutes))
	q.Set("limit", strconv.FormatInt((end-first)/barMS, 10))
	q.Set("start", strconv.FormatInt(first, 10))
	q.Set("end", strconv.FormatInt(end-1, 10))
	var reply apiResponse
	var err error
	for attempt := range 6 {
		if reply, err = a.request(ctx, path, q); err == nil {
			break
		}
		var api *bybitAPIError
		if !errors.As(err, &api) || attempt == 5 {
			return nil, 0, err
		}
		select {
		case <-time.After(time.Duration(10+10*attempt) * time.Second):
		case <-ctx.Done():
			return nil, 0, ctx.Err()
		}
	}
	var parsed struct {
		Symbol, Category string
		List             [][]string
	}
	if err = json.Unmarshal(reply.Result, &parsed); err != nil {
		return nil, 0, err
	}
	if parsed.Symbol != symbol || parsed.Category != "linear" {
		return nil, 0, errors.New("ответ свечей относится к другому контракту")
	}
	result, bad := make([]candle, 0, len(parsed.List)), 0
	for _, raw := range parsed.List {
		row, err := parseCandle(raw, path == "mark-price-kline")
		if err != nil {
			bad++
			continue
		}
		if row.T >= first && row.T < end {
			result = append(result, row)
		}
	}
	return result, bad, nil
}

// fullCandles loads [from, end) page by page (3 at a time: the lab relay shares one address with the trading bot),
// fills gaps with flat candles without volume (Atlas never enters after a candle without volume) and starts at the
// first candle Bybit really has.
func fullCandles(ctx context.Context, api *bybit, symbol, path string, from, end int64) ([]candle, int, error) {
	n := int((end - from) / barMS)
	rows := make([]candle, n)
	type job struct{ a, b int64 }
	jobs := make(chan job)
	var wg sync.WaitGroup
	var mu sync.Mutex
	var firstErr error
	for range 3 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := range jobs {
				chunk, _, err := api.lenientPage(ctx, symbol, path, j.a, j.b)
				mu.Lock()
				if err != nil && firstErr == nil {
					firstErr = err
				}
				for _, c := range chunk {
					rows[(c.T-from)/barMS] = c
				}
				mu.Unlock()
			}
		}()
	}
	for a := from; a < end; a += candleMax * barMS {
		jobs <- job{a, min(end, a+candleMax*barMS)}
	}
	close(jobs)
	wg.Wait()
	if firstErr != nil {
		return nil, 0, firstErr
	}
	gaps := 0
	for i := range rows {
		if rows[i].T != 0 {
			continue
		}
		gaps++
		if i == 0 {
			continue
		}
		if rows[i-1].T == 0 {
			continue
		}
		p := rows[i-1].C
		rows[i] = candle{T: from + int64(i)*barMS, O: p, H: p, L: p, C: p}
	}
	return rows, gaps, nil
}

func loadFull(ctx context.Context, api *bybit, symbol string, end int64) (*marketData, map[string]int, error) {
	tick, freq, launch, err := api.instrument(ctx, symbol)
	if err != nil {
		return nil, nil, err
	}
	day := max((launch/dayMS)*dayMS, historyFrom)
	from, _, err := api.availableHistory(ctx, symbol, boundaries{day, 0, 0, 0, end}, launch)
	if err != nil {
		return nil, nil, err
	}
	if from >= end-90*dayMS {
		return nil, nil, errors.New("слишком короткая история")
	}
	m := &marketData{Version: cacheV, Symbol: symbol, Tick: tick, FundingMinutes: freq, Source: api.base,
		Window: boundaries{from, end, end, end, end}, AvailableFrom: from, FirstTrade: launch}
	gaps := map[string]int{}
	var g int
	if m.Prices, g, err = fullCandles(ctx, api, symbol, "kline", from, end); err != nil {
		return nil, nil, err
	}
	gaps["kline"] = g
	if m.Marks, g, err = fullCandles(ctx, api, symbol, "mark-price-kline", from, end); err != nil {
		return nil, nil, err
	}
	gaps["mark"] = g
	// the first UTC day on which both series exist (Bybit's own history can start later than its listing data says)
	skip := 0
	for skip < len(m.Prices) && (m.Prices[skip].T == 0 || m.Marks[skip].T == 0) {
		skip++
	}
	skip = (skip + barsPerDay - 1) / barsPerDay * barsPerDay
	if skip >= len(m.Prices)-90*barsPerDay {
		return nil, nil, errors.New("слишком короткая история")
	}
	if skip > 0 {
		from += int64(skip) * barMS
		m.Prices, m.Marks = m.Prices[skip:], m.Marks[skip:]
		m.Window, m.AvailableFrom = boundaries{from, end, end, end, end}, from
		gaps["skipped_days"] = skip / barsPerDay
	}
	for i := range m.Prices {
		if m.Prices[i].T == 0 || m.Marks[i].T == 0 {
			return nil, nil, fmt.Errorf("%s: пропуск без предыдущей свечи %s", symbol, timeMS(from+int64(i)*barMS))
		}
	}
	if m.Rates, err = api.getFunding(ctx, symbol, from-8*hourMS, end); err != nil {
		return nil, nil, err
	}
	gaps["funding"] = len(m.Rates)
	return m, gaps, nil
}

type plainCandles struct {
	Symbol                 string
	Tick                   float64
	T                      []int64
	O, H, L, C, V, Q, Mark []float64
}

func savePlain(path string, m *marketData) error {
	p := plainCandles{Symbol: m.Symbol, Tick: m.Tick}
	for i, c := range m.Prices {
		p.T = append(p.T, c.T)
		p.O, p.H, p.L, p.C = append(p.O, c.O), append(p.H, c.H), append(p.L, c.L), append(p.C, c.C)
		p.V, p.Q, p.Mark = append(p.V, c.V), append(p.Q, c.Q), append(p.Mark, m.Marks[i].O)
	}
	return writeFileAtomic(path, func(w io.Writer) error {
		z := gzip.NewWriter(w)
		if err := json.NewEncoder(z).Encode(p); err != nil {
			return err
		}
		return z.Close()
	})
}

// examMain: `atlas -exam specs.json -out result.json [-data dir]` – specs is a list of examSpec.
func examMain(specsPath, out, dataDir string) error {
	raw, err := os.ReadFile(specsPath)
	if err != nil {
		return err
	}
	var specs []examSpec
	if err := json.Unmarshal(raw, &specs); err != nil {
		return err
	}
	ctx := context.Background()
	api := newBybit()
	now, err := api.open(ctx)
	if err != nil {
		return err
	}
	end := now.UTC().Truncate(24 * time.Hour).UnixMilli()
	cache := map[string]*marketData{}
	gapsOf := map[string]map[string]int{}
	results := []examResult{}
	for _, s := range specs {
		m := cache[s.Symbol]
		if m == nil {
			started := time.Now()
			var gaps map[string]int
			m, gaps, err = loadFull(ctx, api, s.Symbol, end)
			if err != nil {
				return fmt.Errorf("%s: %w", s.Symbol, err)
			}
			cache[s.Symbol], gapsOf[s.Symbol] = m, gaps
			fmt.Fprintf(os.Stderr, "%s · история с %s, %d свечей, пропусков %v, %.0f с\n", s.Symbol, dateMS(m.Prices[0].T),
				len(m.Prices), gaps, time.Since(started).Seconds())
			if dataDir != "" {
				if err := os.MkdirAll(dataDir, 0o755); err != nil {
					return err
				}
				if err := savePlain(filepath.Join(dataDir, s.Symbol+".json.gz"), m); err != nil {
					return err
				}
			}
		}
		r := examineFull(m, s)
		r.Gaps = gapsOf[s.Symbol]
		results = append(results, r)
		fmt.Fprintf(os.Stderr, "%s %s · %s → %s · CAGR %.1f %% · PF %.2f · DD %.1f %% · кварталы %s · год %+.1f %% · 3 мес %+.1f %% · %s %v\n",
			s.Symbol, s.ID, r.From, r.To, r.CAGR, r.Full.PF, r.Full.DD, r.Positive, val(r.Year), val(r.Q), r.Verdict, r.Reasons)
	}
	sort.SliceStable(results, func(i, j int) bool { return results[i].Symbol < results[j].Symbol })
	return saveJSON(out, map[string]any{"engine": buildVersion, "end": dateMS(end), "rule": ownerRule,
		"method":  "Atlas 2.2 signals, fills, costs (taker 0.055 %, its slippage model) and funding on the whole Bybit history; 1x, the whole stake per trade; every 3-month block replayed on its own like Atlas quarters, counted back from the last complete UTC day.",
		"results": results})
}

func val(w *examWindow) float64 {
	if w == nil {
		return math.NaN()
	}
	return w.Return
}
