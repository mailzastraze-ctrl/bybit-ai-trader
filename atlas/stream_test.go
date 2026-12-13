package main

import (
	"context"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestCatalogSizeAndUniqueness(t *testing.T) {
	if spaceSize() < 1_000_000_000 {
		t.Fatalf("only %d configurations", spaceSize())
	}
	base := make(map[signalTemplate]bool, len(templates))
	for _, v := range templates {
		if base[v] {
			t.Fatalf("duplicate template %+v", v)
		}
		base[v] = true
	}
	permit := make(map[filterRule]bool)
	for _, v := range filters {
		if permit[v] {
			t.Fatalf("duplicate filter %+v", v)
		}
		permit[v] = true
	}
	for _, i := range []int{0, len(templates) / 2, len(templates) - 1} {
		seen := make(map[int]bool)
		for f := range filters {
			v := makeTask((f*len(templates)+i)*exitVariants, exitVariants)
			if seen[v.e.Filter] {
				t.Fatalf("repeated filter %d for template %d", v.e.Filter, i)
			}
			seen[v.e.Filter] = true
		}
	}
}

func TestCheckpointResumeMatchesUninterruptedStream(t *testing.T) {
	m := fixture()
	b := m.Window
	root := t.TempDir()
	first, limit := batchSize*exitVariants, 2*batchSize*exitVariants
	ctx := context.Background()
	paused := makeSearch(m, 2)
	persist := func(s *ordinalState) error { return saveCheckpoint(root, m.Symbol, b, s) }
	cancelCtx, cancel := context.WithCancel(ctx)
	if err := paused.search(cancelCtx, limit, persist, func(d development) {
		if d.Covered >= first {
			cancel()
		}
	}); err != nil {
		t.Fatal(err)
	}
	if paused.state.Next != first {
		t.Fatalf("paused at %d", paused.state.Next)
	}
	resumed := makeSearch(m, 1)
	var err error
	resumed.state, err = readCheckpoint(root, m.Symbol, b, resumed.state.Digest, legacyRun{})
	if err != nil {
		t.Fatal(err)
	}
	if resumed.state.Next != first {
		t.Fatalf("reopened at %d", resumed.state.Next)
	}
	if err := resumed.search(ctx, limit, persist, func(d development) {
		if d.Covered <= first {
			t.Errorf("repeated completed range at %d", d.Covered)
		}
	}); err != nil {
		t.Fatal(err)
	}
	full := makeSearch(m, 3)
	if err := full.search(ctx, limit, func(*ordinalState) error { return nil }, func(development) {}); err != nil {
		t.Fatal(err)
	}
	a, z := *resumed.state, *full.state
	a.Stats.Seconds, z.Stats.Seconds, a.Stats.Workers, z.Stats.Workers = 0, 0, 0, 0
	if !reflect.DeepEqual(a, z) {
		t.Fatalf("resumption changed counters or shortlisted rules: %+v vs %+v", a.Stats, z.Stats)
	}
	if a.Next != a.Stats.Tested+a.Stats.Pruned+a.Stats.Duplicates+a.Stats.LegacySkipped {
		t.Fatal("count mismatch")
	}
	if err := os.WriteFile(checkpointPath(root, m.Symbol), []byte("interrupted file"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := readCheckpoint(root, m.Symbol, b, resumed.state.Digest, legacyRun{}); err == nil {
		t.Fatal("corrupt checkpoint silently restarted")
	}
}

func TestBoundedSearchCaches(t *testing.T) {
	s := newOrdinalState("snapshot")
	for i := range recentLimit * 3 {
		s.addRecent(string(rune(i + 32)))
	}
	if len(s.Recent) != recentLimit || len(s.seen) != recentLimit {
		t.Fatal("recent signal set grew")
	}
	f := makeFrame(fixture().Prices, 15)
	for n := range featuresPerFrame * 2 {
		f.trend(n + 3)
	}
	if len(f.cache.byKey) != featuresPerFrame || f.cache.order.Len() != featuresPerFrame {
		t.Fatal("feature cache grew")
	}
	var q [3]stats
	for i := range q {
		q[i] = newStats()
	}
	for i := range groupLimit * 5 {
		v := ranked{id: i, score: float64(i), q: q}
		s.retain(taskResult{group: 1, best: foldPick{v, true}})
	}
	g := s.Groups[1]
	if len(g.Best) != groupLimit || g.Best[0].id != groupLimit*5-1 {
		t.Fatal("unbounded shelf or wrong leader")
	}
}

func TestVersion11PrefixReconstruction(t *testing.T) {
	budget := 2_097_152
	total := 0
	ordinal := 0
	for _, frame := range []int{15, 30, 60, 120} {
		for i, dim := range legacyDimensions {
			for p := range dim[0] {
				for l := range dim[1] {
					for _, side := range []int{1, -1} {
						for filter := range 6 {
							base := config{Frame: frame, Entry: entry{i, p, l, side, filter}}
							v := oldRule(task{frame: frame, e: base.Entry}, budget)
							total += v.count
							for _, j := range []int{0, v.count - 1, v.count, 511} {
								id := (j*173 + ordinal*127 + frame*13) % 512
								c := base
								c.Stop, c.Target, c.Hold = id%8, (id/8)%8, id/64
								if v.contains(c) != (j < v.count) {
									t.Fatalf("legacy mismatch %+v %d %d", c, ordinal, j)
								}
							}
							ordinal++
						}
					}
				}
			}
		}
	}
	if ordinal != legacyEntries || total != budget {
		t.Fatalf("legacy prefix: %d entries, %d variants", ordinal, total)
	}
	root := t.TempDir()
	m := fixture()
	digest := marketTrainingDigest(m)
	r := runReport{Version: "1.1.0", Budget: budget, Window: m.Window, Results: []symbolResult{
		{Symbol: m.Symbol, Search: development{Tested: budget, TrainingSHA256: digest}, Findings: []finding{{ID: "seen"}}},
	}}
	if err := saveJSON(filepath.Join(root, "last.json"), r); err != nil {
		t.Fatal(err)
	}
	if err := rememberLegacy(root); err != nil {
		t.Fatal(err)
	}
	prior := previousRuns(root)[m.Symbol]
	s, err := readCheckpoint(root, m.Symbol, m.Window, digest, prior)
	if err != nil || s.LegacyBudget != budget || !s.LegacyAudit {
		t.Fatalf("legacy import failed: %+v %v", s, err)
	}
}
