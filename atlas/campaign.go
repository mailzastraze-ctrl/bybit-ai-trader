package main

import (
	"context"
	"errors"
	"fmt"
	"path/filepath"
	"slices"
	"time"
)

type campaignOptions struct {
	legacy         map[string]legacyRun
	symbols        []string
	root           string
	workers        int
	refresh, audit bool
}

func reportCopy(r *runReport) *runReport {
	v := *r
	v.Results = slices.Clone(r.Results)
	return &v
}

func totals(r *runReport) {
	r.Tested, r.Covered, r.Pruned, r.Duplicates, r.LegacySkipped, r.Space, r.Passed = 0, 0, 0, 0, 0, 0, 0
	for _, item := range r.Results {
		r.Tested += item.Search.Tested
		r.Covered += item.Search.Covered
		r.Pruned += item.Search.Pruned
		r.Duplicates += item.Search.Duplicates
		r.LegacySkipped += item.Search.LegacySkipped
		r.Space += item.Search.Space
		for _, f := range item.Findings {
			if f.Passed {
				r.Passed++
			}
		}
	}
}

func matchedMarket(ctx context.Context, api *bybit, root, symbol string, b boundaries, note func(string)) (*marketData, dataSummary, error) {
	if m, hash := readCache(root, symbol); m != nil && m.Window == b {
		rates, _ := m.fundingQuality()
		return m, m.summary(rates, hash, true, 0), nil
	}
	if api.base == "" {
		if _, err := api.open(ctx); err != nil {
			return nil, dataSummary{}, err
		}
	}
	return api.load(ctx, root, symbol, b, note)
}

func finishedCampaign(r *runReport, started time.Time) {
	totals(r)
	r.Elapsed = time.Since(started).Seconds()
	r.Finished = time.Now().UTC().Format(time.RFC3339Nano)
}

func marketTrainingDigest(m *marketData) string {
	return trainingDigest(m, int((m.Window[3]-m.start())/barMS))
}

func startCampaign(ctx context.Context, o campaignOptions, publish func(*runReport, update), note func(string)) (*runReport, error) {
	started := time.Now()
	r := &runReport{Version: buildVersion, Started: started.UTC().Format(time.RFC3339Nano), Symbols: o.symbols,
		Continuous: true, Workers: o.workers, CorrectionSlots: slotsPerSymbol * len(o.symbols), Results: []symbolResult{}}
	api := newBybit()
	defer api.client.CloseIdleConnections()
	b, err := pinnedWindow(func() (time.Time, error) { return api.open(ctx) }, o.root, o.refresh && !o.audit)
	if err != nil {
		return nil, err
	}
	r.Window = b
	o.legacy = previousRuns(o.root)
	count := 0
	for _, symbol := range o.symbols {
		if ctx.Err() != nil {
			finishedCampaign(r, started)
			return r, nil
		}
		publish(nil, update{Phase: "data", Detail: "Проверка истории и точки продолжения", Symbol: symbol})
		item := symbolResult{Symbol: symbol, Findings: []finding{}}
		m, data, e := matchedMarket(ctx, api, o.root, symbol, b, note)
		item.Data = data
		switch {
		case errors.Is(e, errUnknownContract):
			item.Notice = e.Error()
		case e != nil:
			item.Error = e.Error()
		case m == nil:
			item.Notice = "Для поиска нужны два полных квартала перед Q4"
		default:
			state, e := readCheckpoint(o.root, symbol, b, marketTrainingDigest(m), o.legacy[symbol])
			if e != nil {
				item.Error = e.Error()
				break
			}
			exam, e := readExam(o.root, symbol, b)
			if e != nil {
				item.Error = e.Error()
				break
			}
			item.Search = state.Stats
			if exam != nil && exam.Completed {
				showQ4(&item, exam)
			}
			if state.Next > 0 {
				note(fmt.Sprintf("%s · продолжение с %d конфигураций", symbol, state.Next))
			}
			count++
		}
		r.Results = append(r.Results, item)
	}
	totals(r)
	if count == 0 {
		finishedCampaign(r, started)
		return r, nil
	}
	if o.audit {
		err := auditCampaign(ctx, o, r, api, publish, note)
		finishedCampaign(r, started)
		return r, err
	}
	publish(reportCopy(r), update{Phase: "search", Detail: "Идёт поиск на обучающих кварталах", Done: r.Covered})
	var nextStart time.Time
	for ctx.Err() == nil {
		work := false
		for i := range r.Results {
			item := &r.Results[i]
			if item.Search.Space == 0 || item.Search.Covered >= spaceSize() || item.Error != "" || ctx.Err() != nil {
				continue
			}
			work = true
			m, _, err := matchedMarket(ctx, api, o.root, item.Symbol, b, note)
			if ctx.Err() != nil {
				break
			}
			if err != nil || m == nil {
				return r, fmt.Errorf("%s · не удалось открыть снимок для продолжения: %v", item.Symbol, err)
			}
			u := makeSearch(m, o.workers)
			u.state, err = readCheckpoint(o.root, item.Symbol, b, u.state.Digest, o.legacy[item.Symbol])
			if err != nil {
				return r, err
			}
			target := spaceSize()
			if count > 1 {
				target = min(target, u.state.Next+32*batchSize*exitVariants)
			}
			lastQ4Attempt := -1
			showCheckpoint := func(s *ordinalState) error {
				item.Search = s.Stats
				quick := u.shortlist(false)
				item.Search.WalkForwardGroups = quick.WalkForwardGroups
				fits, err := findingsFor(context.Background(), m, quick, r.CorrectionSlots, false)
				if err != nil {
					return err
				}
				audited := []finding{}
				for _, f := range item.Findings {
					if !f.Preview {
						audited = append(audited, f)
					}
				}
				item.Findings = append(audited, fits...)
				totals(r)
				if ctx.Err() != nil || item.Examined || s.Next == lastQ4Attempt {
					return nil
				}
				lastQ4Attempt = s.Next
				exam, err := readExam(o.root, item.Symbol, b)
				if err != nil {
					return err
				}
				if exam == nil && len(quick.Finalists) > 0 {
					exam, err = freezeQ4(o.root, r, item, u)
					if err != nil {
						return err
					}
				}
				if exam == nil {
					if len(quick.Finalists) == 0 && s.Stats.Tested > 0 {
						item.Q4Note = "Пока нет кандидатов, прошедших Walk-Forward"
					}
					return nil
				}
				publish(reportCopy(r), update{Phase: "audit", Symbol: item.Symbol, Detail: "Расчёт сделок за последние три месяца", Done: r.Covered})
				if err := finishQ4(ctx, o.root, r.Window, item, m, u.state.Digest, exam); err != nil {
					return err
				}
				if item.Examined {
					totals(r)
					if err := saveJSON(filepath.Join(o.root, "last.json"), r); err != nil {
						note("Не удалось сохранить общий отчёт: " + err.Error())
					}
					publish(reportCopy(r), update{Phase: "search", Symbol: item.Symbol, Detail: "Q4 рассчитан · поиск продолжается", Done: r.Covered})
				}
				return nil
			}
			if u.state.Next > 0 && !item.Examined {
				if err := showCheckpoint(u.state); err != nil {
					return r, err
				}
			}
			tickerStart := time.Now()
			baseTested := u.state.Stats.Tested
			updateNow := func(d development) {
				item.Search = d
				now := time.Now()
				if !nextStart.IsZero() && now.Before(nextStart) {
					return
				}
				nextStart = now.Add(450 * time.Millisecond)
				rate := float64(d.Tested-baseTested) / max(.001, time.Since(tickerStart).Seconds())
				totals(r)
				publish(reportCopy(r), update{Phase: "search", Detail: "Идёт поиск на обучающих кварталах", Symbol: item.Symbol, Done: r.Covered, Rate: rate})
			}
			err = u.search(ctx, target, func(s *ordinalState) error {
				if err := saveCheckpoint(o.root, item.Symbol, b, s); err != nil {
					return err
				}
				return showCheckpoint(s)
			}, updateNow)
			totals(r)
			if err != nil {
				finishedCampaign(r, started)
				return r, err
			}
		}
		if !work {
			if ctx.Err() != nil {
				break
			}
			if err := auditCampaign(ctx, o, r, api, publish, note); err != nil {
				return r, err
			}
			totals(r)
			publish(reportCopy(r), update{Phase: "exhausted", Detail: "Все уникальные варианты этого снимка рассмотрены", Done: r.Covered})
			<-ctx.Done()
			break
		}
	}
	finishedCampaign(r, started)
	return r, nil
}

func auditCampaign(ctx context.Context, o campaignOptions, r *runReport, api *bybit, publish func(*runReport, update), note func(string)) error {
	toCheck := make(map[string]*frozenExam)
	for i := range r.Results {
		item := &r.Results[i]
		if ctx.Err() != nil {
			return nil
		}
		if item.Examined || item.Search.Tested == 0 || item.Error != "" {
			continue
		}
		exam, err := readExam(o.root, item.Symbol, r.Window)
		if err != nil {
			return err
		}
		if exam == nil {
			publish(reportCopy(r), update{Phase: "audit", Symbol: item.Symbol, Detail: "Устойчивость параметров и фиксация кандидатов"})
			m, _, err := matchedMarket(ctx, api, o.root, item.Symbol, r.Window, note)
			if err != nil {
				return err
			}
			if m == nil {
				continue
			}
			u := makeSearch(m, o.workers)
			u.state, err = readCheckpoint(o.root, item.Symbol, r.Window, u.state.Digest, o.legacy[item.Symbol])
			if err != nil {
				return err
			}
			exam, err = freezeQ4(o.root, r, item, u)
			if err != nil {
				return err
			}
		}
		if exam != nil {
			toCheck[item.Symbol] = exam
		}
	}
	for i := range r.Results {
		item := &r.Results[i]
		exam := toCheck[item.Symbol]
		if exam == nil {
			continue
		}
		if ctx.Err() != nil {
			return nil
		}
		publish(reportCopy(r), update{Phase: "audit", Symbol: item.Symbol, Detail: "Независимый экзамен Q4"})
		m, _, err := matchedMarket(ctx, api, o.root, item.Symbol, r.Window, note)
		if err != nil {
			return err
		}
		if m == nil {
			return fmt.Errorf("%s · сохранённый список экзамена относится к другому снимку", item.Symbol)
		}
		if err := finishQ4(ctx, o.root, r.Window, item, m, marketTrainingDigest(m), exam); err != nil {
			return err
		}
	}
	return nil
}

func freezeQ4(root string, r *runReport, item *symbolResult, u *streamSearch) (*frozenExam, error) {
	picked := u.shortlist(true)
	item.Search = picked
	if len(picked.Finalists) == 0 {
		item.Q4Note = "Пока нет кандидатов, прошедших проверку устойчивости"
		return nil, nil
	}
	exam := &frozenExam{End: r.Window[4], Symbol: item.Symbol, Digest: u.state.Digest,
		Slots: r.CorrectionSlots, Finalists: picked.Finalists, PriorAudit: u.state.LegacyAudit}
	return exam, saveJSON(examPath(root, item.Symbol), exam)
}

func finishQ4(ctx context.Context, root string, b boundaries, item *symbolResult, m *marketData, digest string, exam *frozenExam) error {
	if exam.End != b[4] || exam.Digest != digest {
		return fmt.Errorf("%s · сохранённый список экзамена относится к другому снимку", item.Symbol)
	}
	if !exam.Completed {
		rows, err := examine(ctx, m, development{Finalists: exam.Finalists}, exam.Slots)
		if errors.Is(err, context.Canceled) {
			return nil
		}
		if err != nil {
			return err
		}
		if exam.PriorAudit {
			for i := range rows {
				rows[i].Passed = false
				rows[i].Reasons = append(rows[i].Reasons, "Этот Q4 уже просматривался в Atlas 1.1")
				rows[i].describeOutcome(exam.Slots)
			}
		}
		exam.Findings, exam.Completed = rows, true
		if err := saveJSON(examPath(root, item.Symbol), exam); err != nil {
			return err
		}
	}
	showQ4(item, exam)
	return nil
}

func showQ4(item *symbolResult, exam *frozenExam) {
	rows := slices.Clone(exam.Findings)
	for i := range rows {
		rows[i].describeOutcome(exam.Slots)
	}
	for _, f := range item.Findings {
		if f.Preview {
			rows = append(rows, f)
		}
	}
	item.Findings, item.Examined, item.Q4Note = rows, true, ""
}
