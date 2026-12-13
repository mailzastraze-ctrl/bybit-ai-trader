package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"time"
)

const buildVersion = "2.2.0"

// This version describes the search catalogue and the persisted cursor.
const checkpointVersion = "2.0.0"

type symbolResult struct {
	Symbol   string      `json:"symbol"`
	Data     dataSummary `json:"data"`
	Search   development `json:"search"`
	Findings []finding   `json:"findings"`
	Examined bool        `json:"examined"`
	Q4Note   string      `json:"q4Note,omitempty"`
	Error    string      `json:"error,omitempty"`
	Notice   string      `json:"notice,omitempty"`
}

type manifestRow struct {
	Symbol         string   `json:"symbol"`
	TrainingSHA256 string   `json:"trainingSHA256"`
	Frozen         []config `json:"frozen"`
}

type runReport struct {
	Version         string         `json:"version"`
	Started         string         `json:"started"`
	Finished        string         `json:"finished"`
	Window          boundaries     `json:"window"`
	Symbols         []string       `json:"symbols"`
	Results         []symbolResult `json:"results"`
	Budget          int            `json:"budget"`
	Tested          int            `json:"tested"`
	Covered         int            `json:"covered"`
	Pruned          int            `json:"pruned"`
	Duplicates      int            `json:"duplicates"`
	LegacySkipped   int            `json:"legacySkipped"`
	Space           int            `json:"space"`
	Continuous      bool           `json:"continuous"`
	Passed          int            `json:"passed"`
	Workers         int            `json:"workers"`
	Elapsed         float64        `json:"elapsed"`
	FrozenHash      string         `json:"frozenHash"`
	Frozen          []manifestRow  `json:"frozen"`
	CorrectionSlots int            `json:"correctionSlots"`
	Replay          bool           `json:"replay"`
}

type update struct {
	Phase  string  `json:"phase"`
	Detail string  `json:"detail"`
	Symbol string  `json:"symbol,omitempty"`
	Done   int     `json:"done"`
	Total  int     `json:"total"`
	Rate   float64 `json:"rate"`
}

type runOptions struct {
	symbols         []string
	budget, workers int
	cache           string
	replayDate      time.Time
}

func saveJSON(path string, v any) error {
	return writeFileAtomic(path, func(w io.Writer) error {
		enc := json.NewEncoder(w)
		enc.SetEscapeHTML(false)
		enc.SetIndent("", "  ")
		return enc.Encode(v)
	})
}

func run(ctx context.Context, o runOptions, progress func(update), log func(string)) (*runReport, error) {
	started := time.Now()
	r := &runReport{Version: buildVersion, Started: started.UTC().Format(time.RFC3339Nano), Symbols: o.symbols,
		Budget: o.budget, Workers: o.workers, CorrectionSlots: slotsPerSymbol * len(o.symbols), Replay: !o.replayDate.IsZero(),
		Frozen: []manifestRow{}, Results: make([]symbolResult, 0, len(o.symbols))}
	total := o.budget * len(o.symbols)
	api := newBybit()
	defer api.client.CloseIdleConnections()
	asOf := o.replayDate
	if asOf.IsZero() {
		progress(update{Phase: "data", Detail: "Подключение к Bybit", Total: total})
		var err error
		asOf, err = api.open(ctx)
		if err != nil {
			return nil, err
		}
	}
	r.Window = window(asOf)
	inputs := make(map[string]*marketData, len(o.symbols))
	for _, s := range o.symbols {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		item := symbolResult{Symbol: s, Findings: []finding{}}
		progress(update{Phase: "data", Symbol: s, Detail: "Загрузка и проверка истории", Done: r.Tested, Total: total})
		var m *marketData
		var err error
		if r.Replay {
			var hash string
			m, hash = readCache(o.cache, s)
			if m == nil || m.Window != r.Window {
				err = fmt.Errorf("нет проверенного снимка %s на %s", s, dateMS(r.Window[4]))
			} else {
				hist, _ := m.fundingQuality()
				item.Data = m.summary(hist, hash, true, 0)
			}
		} else {
			m, item.Data, err = api.load(ctx, o.cache, s, r.Window, log)
		}
		if err != nil {
			if errors.Is(err, errUnknownContract) {
				item.Notice = err.Error()
			} else {
				item.Error = err.Error()
			}
			log(fmt.Sprintf("%s · %s", s, err))
			r.Results = append(r.Results, item)
			continue
		}
		if m == nil {
			item.Notice = "Для поиска нужны два полных квартала перед кварталом проверки"
			if item.Data.FirstTrade > 0 {
				item.Notice = fmt.Sprintf("Первая свеча %s. %s", dateMS(item.Data.FirstTrade), item.Notice)
			}
			log(fmt.Sprintf("%s · %s", s, item.Notice))
			r.Results = append(r.Results, item)
			continue
		}
		log(fmt.Sprintf("%s · сверено %d свечей, %d выплат funding", s, item.Data.Bars, item.Data.FundingEvents))
		inputs[s] = m
		since := time.Now()
		detail := "Поиск на кварталах 1–3"
		if item.Data.Partial {
			detail = "Предварительный поиск на кварталах 2–3"
		}
		item.Search, err = develop(ctx, m, o.budget, o.workers, func(n int) {
			elapsed := max(0.01, time.Since(since).Seconds())
			progress(update{Phase: "search", Symbol: s, Detail: detail, Done: r.Tested + n, Total: total, Rate: float64(n) / elapsed})
		})
		if err != nil {
			return nil, err
		}
		r.Tested += item.Search.Tested
		r.Covered += item.Search.Covered
		r.Pruned += item.Search.Pruned
		r.Duplicates += item.Search.Duplicates
		r.Space += item.Search.Space
		log(fmt.Sprintf("%s · %d проверок за %.2f с", s, item.Search.Tested, item.Search.Seconds))
		row := manifestRow{Symbol: s, TrainingSHA256: item.Search.TrainingSHA256, Frozen: []config{}}
		for _, final := range item.Search.Finalists {
			row.Frozen = append(row.Frozen, final.Choice.cfg)
		}
		r.Frozen = append(r.Frozen, row)
		r.Results = append(r.Results, item)
	}
	freeze, err := json.Marshal(r.Frozen)
	if err != nil {
		return nil, err
	}
	hash := sha256.Sum256(freeze)
	r.FrozenHash = hex.EncodeToString(hash[:])
	if len(inputs) > 0 {
		manifest := struct {
			Hash       string        `json:"sha256"`
			Window     boundaries    `json:"window"`
			Candidates []manifestRow `json:"candidates"`
		}{r.FrozenHash, r.Window, r.Frozen}
		if err := saveJSON(filepath.Join(o.cache, "frozen.json"), manifest); err != nil {
			log(fmt.Sprintf("Не удалось сохранить журнал фиксации: %v", err))
		}
	}
	for i := range r.Results {
		item := &r.Results[i]
		if inputs[item.Symbol] == nil {
			continue
		}
		progress(update{Phase: "audit", Symbol: item.Symbol, Detail: "Независимая проверка квартала 4", Done: r.Tested, Total: total})
		rows, err := examine(ctx, inputs[item.Symbol], item.Search, r.CorrectionSlots)
		if err != nil {
			return nil, err
		}
		item.Findings = append(item.Findings, rows...)
		item.Examined = len(rows) > 0
		for _, f := range item.Findings {
			if f.Passed {
				r.Passed++
			}
		}
	}
	r.Elapsed = time.Since(started).Seconds()
	r.Finished = time.Now().UTC().Format(time.RFC3339)
	return r, nil
}
