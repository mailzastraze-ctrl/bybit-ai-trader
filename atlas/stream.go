package main

import (
	"context"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"runtime"
	"slices"
	"sync"
	"sync/atomic"
	"time"
)

const (
	groupLimit         = 8
	recentLimit        = 4096
	batchSize          = 72
	checkpointInterval = 3 * time.Second
)

type diskRank struct {
	Cfg   config
	ID    int
	Score float64
	Q     [3][8]float64
}

func (v ranked) MarshalJSON() ([]byte, error) {
	out := diskRank{Cfg: v.cfg, ID: v.id, Score: v.score}
	for i, q := range v.q {
		out.Q[i] = [8]float64{float64(q.trades), float64(q.wins), q.gains, q.losses, q.equity, q.peak, q.low, q.drawdown}
	}
	return json.Marshal(out)
}

func (v *ranked) UnmarshalJSON(raw []byte) error {
	var d diskRank
	if err := json.Unmarshal(raw, &d); err != nil {
		return err
	}
	v.cfg, v.id, v.score = d.Cfg, d.ID, d.Score
	for i, q := range d.Q {
		v.q[i] = stats{trades: int(q[0]), wins: int(q[1]), gains: q[2], losses: q[3], equity: q[4], peak: q[5], low: q[6], drawdown: q[7]}
	}
	return nil
}

type ordinalState struct {
	Version      string
	Digest       string
	Next         int
	Stats        development
	Groups       map[int]*groupResults
	Recent       []string
	RecentHead   int
	LegacyBudget int
	LegacyAudit  bool
	seen         map[string]bool
}

func newOrdinalState(digest string) *ordinalState {
	return &ordinalState{Version: checkpointVersion, Digest: digest, Groups: make(map[int]*groupResults),
		seen: make(map[string]bool), Stats: development{TrainingSHA256: digest, Entries: len(templates) * len(filters), Space: spaceSize()}}
}

func (s *ordinalState) addRecent(key string) {
	if len(s.Recent) < recentLimit {
		s.Recent = append(s.Recent, key)
	} else {
		delete(s.seen, s.Recent[s.RecentHead])
		s.Recent[s.RecentHead] = key
		s.RecentHead = (s.RecentHead + 1) % recentLimit
	}
	s.seen[key] = true
}

type streamSearch struct {
	p       *tape
	index   *rangeIndex
	frames  map[int]*frameData
	workers int
	state   *ordinalState
}

func makeSearch(m *marketData, workers int) *streamSearch {
	p := newTape(m, 3)
	w := min(max(1, workers), runtime.GOMAXPROCS(0))
	out := &streamSearch{p: p, index: makeIndex(p.c), frames: make(map[int]*frameData),
		workers: w, state: newOrdinalState(trainingDigest(m, len(p.c)))}
	for _, minutes := range frames {
		out.frames[minutes] = makeFrame(p.c, minutes)
	}
	return out
}

func groupNumber(t task) int {
	key := (t.frame*len(families) + t.e.Family) * 2
	if t.e.Side < 0 {
		key++
	}
	return key
}

func parallelBatch(n, workers int, work func(int, int)) {
	var next atomic.Int32
	var wg sync.WaitGroup
	for worker := range min(n, workers) {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for {
				i := int(next.Add(1)) - 1
				if i >= n {
					return
				}
				work(worker, i)
			}
		}()
	}
	wg.Wait()
}

type plannedTask struct {
	t         task
	signals   []signal
	empty     bool
	duplicate bool
	key       string
}

func (u *streamSearch) plan(t task) plannedTask {
	all := u.frames[t.frame].signals(t.e)
	firstQuarter := u.p.firstTrain
	low, high := u.p.quarter[firstQuarter], u.p.quarter[3]
	var counts [3]int
	clean := all[:0]
	q := firstQuarter
	for _, s := range all {
		if s.at >= high {
			break
		}
		if s.at <= low {
			continue
		}
		for s.at >= u.p.quarter[q+1] {
			q++
		}
		if s.at == u.p.quarter[q] || u.p.c[s.at-1].V == 0 {
			continue
		}
		clean = append(clean, s)
		counts[q]++
	}
	// A missing trading minimum in every rolling training fold
	// also precludes a quarterly finalist in the main search.
	possible := false
	for j := firstQuarter; j < 2; j++ {
		possible = possible || counts[j] >= minQuarterTrades
	}
	if !possible {
		return plannedTask{t: t, empty: true}
	}
	out := plannedTask{t: t, signals: clean}
	if t.offset == 0 && t.count == exitVariants {
		// ATR is fixed by the timeframe and the snapshot. These timestamps
		// therefore identify the executable signals for this rule family.
		h := sha256.New()
		var b [4]byte
		binary.LittleEndian.PutUint32(b[:], uint32(groupNumber(t)))
		_, _ = h.Write(b[:])
		for _, s := range clean {
			binary.LittleEndian.PutUint32(b[:], uint32(s.at))
			_, _ = h.Write(b[:])
		}
		var sum [32]byte
		out.key = hex.EncodeToString(h.Sum(sum[:0])[:16])
	}
	return out
}

func (u *streamSearch) evaluate(plan plannedTask, scratch [3][]preparedSignal) (taskResult, [3][]preparedSignal) {
	t := plan.t
	prior := oldRule(t, u.state.LegacyBudget)
	out := taskResult{group: groupNumber(t)}
	prepare := u.p.prepareInto(u.index, plan.signals, t.e.Side, t.frame/baseMinutes, scratch)
	for i := range t.count {
		c, id := exitGrid(t, i)
		if prior.contains(c) {
			out.legacy++
			continue
		}
		var q [3]stats
		valid := true
		for j := u.p.firstTrain; j < 3; j++ {
			q[j] = fastReplay(prepare[j], c)
			valid = valid && finite(q[j].equity) && finite(q[j].gains) && finite(q[j].losses)
		}
		out.tested++
		if !valid {
			continue
		}
		if q[0].trades+q[1].trades+q[2].trades > 0 {
			out.active++
		}
		for j := u.p.firstTrain; j < 2; j++ {
			if score, pass := foldScore(q[j]); pass {
				v := ranked{c, id, score, q}
				if !out.folds[j].Valid || better(v, out.folds[j].Item) {
					out.folds[j] = foldPick{v, true}
				}
			}
		}
		if score, pass := trainingScore(q[u.p.firstTrain:]); pass {
			out.eligible++
			v := ranked{c, id, score, q}
			if !out.best.Valid || better(v, out.best.Item) {
				out.best = foldPick{v, true}
			}
		}
	}
	return out, prepare
}

func compareRank(a, b ranked) int {
	if better(a, b) {
		return -1
	}
	if better(b, a) {
		return 1
	}
	return 0
}

func (s *ordinalState) retain(r taskResult) {
	s.Stats.Tested += r.tested
	s.Stats.LegacySkipped += r.legacy
	s.Stats.Active += r.active
	s.Stats.Eligible += r.eligible
	if !r.best.Valid && !r.folds[0].Valid && !r.folds[1].Valid {
		return
	}
	g := s.Groups[r.group]
	if g == nil {
		g = &groupResults{}
		s.Groups[r.group] = g
	}
	if r.best.Valid {
		if len(g.Best) < groupLimit {
			g.Best = append(g.Best, r.best.Item)
			slices.SortFunc(g.Best, compareRank)
		} else if better(r.best.Item, g.Best[len(g.Best)-1]) {
			g.Best[len(g.Best)-1] = r.best.Item
			slices.SortFunc(g.Best, compareRank)
		}
	}
	for i, v := range r.folds {
		if v.Valid && (!g.Folds[i].Valid || better(v.Item, g.Folds[i].Item)) {
			g.Folds[i] = v
		}
	}
}

func (u *streamSearch) batch(limit int, scratch [][3][]preparedSignal) {
	s := u.state
	next := s.Next
	var todo []task
	for next < limit && len(todo) < batchSize {
		t := makeTask(next, limit-next)
		todo = append(todo, t)
		next += t.count
	}
	plans := make([]plannedTask, len(todo))
	parallelBatch(len(todo), u.workers, func(_, i int) { plans[i] = u.plan(todo[i]) })
	var pending []plannedTask
	for _, plan := range plans {
		if plan.empty {
			s.Stats.Pruned += plan.t.count
			continue
		}
		if plan.key != "" {
			if s.seen[plan.key] {
				s.Stats.Duplicates += plan.t.count
				continue
			}
			s.addRecent(plan.key)
		}
		pending = append(pending, plan)
	}
	results := make([]taskResult, len(pending))
	parallelBatch(len(pending), u.workers, func(worker, i int) {
		results[i], scratch[worker] = u.evaluate(pending[i], scratch[worker])
	})
	for _, row := range results {
		s.retain(row)
	}
	s.Next = next
	s.Stats.Covered = next
	s.Stats.Workers = u.workers
}

func (u *streamSearch) search(ctx context.Context, stopAt int, persist func(*ordinalState) error, notify func(development)) error {
	s := u.state
	last := time.Now()
	scratch := make([][3][]preparedSignal, u.workers)
	for s.Next < stopAt && ctx.Err() == nil {
		start := time.Now()
		u.batch(stopAt, scratch)
		s.Stats.Seconds += time.Since(start).Seconds()
		notify(s.Stats)
		if time.Since(last) >= checkpointInterval {
			if err := persist(s); err != nil {
				return err
			}
			last = time.Now()
		}
	}
	return persist(s)
}

func (u *streamSearch) shortlist(independent bool) development {
	out := u.state.Stats
	var all []finalist
	for _, g := range u.state.Groups {
		if !walkForwardPass(g, u.p.firstTrain) {
			continue
		}
		out.WalkForwardGroups++
		for _, c := range g.Best {
			all = append(all, finalist{Choice: c, Folds: [2]ranked{g.Folds[0].Item, g.Folds[1].Item}})
			if !independent {
				break
			}
		}
	}
	slices.SortFunc(all, func(a, b finalist) int { return compareRank(a.Choice, b.Choice) })
	seen := make(map[int]bool)
	for _, d := range all {
		c := d.Choice.cfg
		f := c.Entry.Family
		if seen[f] {
			continue
		}
		if independent {
			d.Stable, d.Neighbors = stability(u.p, u.frames[c.Frame], c)
			if 5*d.Stable < 3*d.Neighbors {
				continue
			}
			out.Stable++
		}
		seen[f] = true
		out.Finalists = append(out.Finalists, d)
		if len(out.Finalists) == slotsPerSymbol {
			break
		}
	}
	return out
}

func develop(ctx context.Context, m *marketData, budget, workers int, progress func(int)) (development, error) {
	if m.firstTrainingQuarter() > 1 {
		return development{}, fmt.Errorf("для Walk-Forward нужны два полных квартала до независимой проверки")
	}
	u := makeSearch(m, workers)
	err := u.search(ctx, min(budget, spaceSize()), func(*ordinalState) error { return nil }, func(d development) { progress(d.Covered) })
	if err != nil {
		return development{}, err
	}
	if ctx.Err() != nil {
		return development{}, ctx.Err()
	}
	return u.shortlist(true), nil
}
