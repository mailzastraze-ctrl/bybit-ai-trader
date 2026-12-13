package main

import (
	"compress/gzip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"
)

const checkpointBytes = 16 << 20

func readSmallJSON(path string, v any) (bool, error) {
	file, err := os.Open(path)
	if errors.Is(err, os.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, checkpointBytes+1))
	if err != nil {
		return false, err
	}
	if len(data) > checkpointBytes {
		return false, errors.New("превышен размер сохранённого состояния")
	}
	return true, json.Unmarshal(data, v)
}

type checkpointEnvelope struct {
	End      int64
	Research *ordinalState
}

func checkpointPath(root, symbol string) string {
	return filepath.Join(root, "search-v2", symbol+".json.gz")
}

func saveCheckpoint(root, symbol string, b boundaries, s *ordinalState) error {
	return writeFileAtomic(checkpointPath(root, symbol), func(w io.Writer) error {
		z, err := gzip.NewWriterLevel(w, gzip.BestSpeed)
		if err != nil {
			return err
		}
		err = json.NewEncoder(z).Encode(checkpointEnvelope{b[4], s})
		closing := z.Close()
		if err != nil {
			return err
		}
		return closing
	})
}

func readCheckpoint(root, symbol string, b boundaries, digest string, legacy legacyRun) (*ordinalState, error) {
	start := func() *ordinalState {
		s := newOrdinalState(digest)
		if legacy.End == b[4] && legacy.Digest == digest {
			s.LegacyBudget = legacy.Budget
			s.LegacyAudit = legacy.AuditShown
		}
		return s
	}
	f, err := os.Open(checkpointPath(root, symbol))
	if errors.Is(err, os.ErrNotExist) {
		return start(), nil
	}
	if err != nil {
		return nil, err
	}
	defer f.Close()
	z, err := gzip.NewReader(f)
	if err != nil {
		return nil, err
	}
	defer z.Close()
	raw, err := io.ReadAll(io.LimitReader(z, checkpointBytes+1))
	if err != nil {
		return nil, err
	}
	if len(raw) > checkpointBytes {
		return nil, errors.New("превышен размер точки продолжения")
	}
	var d checkpointEnvelope
	if err := json.Unmarshal(raw, &d); err != nil {
		return nil, err
	}
	if d.End != b[4] {
		return start(), nil
	}
	s := d.Research
	if s == nil || s.Version != checkpointVersion || s.Digest != digest || s.Stats.TrainingSHA256 != digest ||
		s.Next < 0 || s.Next > spaceSize() || s.Stats.Covered != s.Next ||
		s.Stats.Space != spaceSize() || s.Stats.Tested+s.Stats.Duplicates+s.Stats.Pruned+s.Stats.LegacySkipped != s.Next ||
		len(s.Groups) > len(families)*len(frames)*2 || s.Groups == nil || len(s.Recent) > recentLimit ||
		s.RecentHead < 0 || s.RecentHead >= recentLimit {
		return nil, fmt.Errorf("%s · сохранённая точка относится к другому снимку данных или версии", symbol)
	}
	for _, g := range s.Groups {
		if g == nil || len(g.Best) > groupLimit {
			return nil, errors.New("повреждён список отобранных кандидатов")
		}
	}
	s.seen = make(map[string]bool, len(s.Recent))
	for _, key := range s.Recent {
		s.seen[key] = true
	}
	return s, nil
}

type frozenExam struct {
	End            int64
	Symbol, Digest string
	Slots          int
	Finalists      []finalist
	Findings       []finding
	Completed      bool
	PriorAudit     bool
}

func examPath(root, symbol string) string {
	return filepath.Join(root, "exam-v2", symbol+".json")
}

func readExam(root, symbol string, b boundaries) (*frozenExam, error) {
	var exam frozenExam
	exists, err := readSmallJSON(examPath(root, symbol), &exam)
	if err != nil {
		return nil, err
	}
	if !exists || exam.End != b[4] {
		return nil, nil
	}
	if exam.Symbol != symbol || exam.Slots < slotsPerSymbol || len(exam.Finalists) > slotsPerSymbol ||
		len(exam.Findings) > slotsPerSymbol || (exam.Completed && len(exam.Findings) != len(exam.Finalists)) {
		return nil, errors.New("повреждён сохранённый независимый тест")
	}
	return &exam, nil
}

func restoreAssessments(root string, r *runReport) {
	for i := range r.Results {
		row := &r.Results[i]
		var exam *frozenExam
		if row.Examined && r.Version != buildVersion {
			exam, _ = readExam(root, row.Symbol, r.Window)
		}
		for j := range row.Findings {
			f := &row.Findings[j]
			slots := f.AuditSlots
			if !f.Preview && slots == 0 && exam != nil && exam.Completed {
				for _, saved := range exam.Findings {
					if f.ID == saved.ID && f.P == saved.P && f.AdjustedP == saved.AdjustedP {
						slots = exam.Slots
						break
					}
				}
			}
			f.describeOutcome(slots)
		}
	}
}

func pinnedWindow(ctxClock func() (time.Time, error), root string, refresh bool) (boundaries, error) {
	path := filepath.Join(root, "window-v2.json")
	var stored boundaries
	if !refresh {
		exists, err := readSmallJSON(path, &stored)
		if err != nil {
			return boundaries{}, err
		}
		if exists && stored[4] > 0 && stored == window(time.UnixMilli(stored[4])) {
			return stored, nil
		}
	}
	t, err := ctxClock()
	if err != nil {
		return boundaries{}, err
	}
	now := window(t)
	if err := saveJSON(path, now); err != nil {
		return boundaries{}, err
	}
	return now, nil
}
