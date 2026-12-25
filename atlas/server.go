package main

// Headless Atlas for the owner's server (Railway service «atlas», 13.12.2026): the same continuous
// search, checkpoints and Q4 exam as the desktop program, run forever on a fixed list of contracts.
// Nothing is computed twice: the cursor and the bounded candidate groups live on the volume and a
// restart continues where it stopped; a new snapshot of the market (ATLAS_ROLL_DAYS, default 30, or
// when every variant of the snapshot has been tried) starts a fresh search on fresh data, and the
// findings of the old snapshot are kept in a small archive. Every finding that reached the Q4 exam
// is also replayed on its whole Bybit history in 3-month blocks (the owner's criteria, exam.go).
//
// HTTP: /health (open) and everything under /<ATLAS_TOKEN>/ – the program's own interface and API
// plus /api/summary (compact state for the control room) and /api/exams.

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	ossignal "os/signal"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

const serverHost = "atlas.internal"

type ownerExam struct {
	Key      string      `json:"key"`
	Symbol   string      `json:"symbol"`
	ID       string      `json:"id"`
	Window   int64       `json:"window"`
	Checked  string      `json:"checked"`
	Error    string      `json:"error,omitempty"`
	Result   *examResult `json:"result,omitempty"`
	Finding  *finding    `json:"finding,omitempty"`
	Archived bool        `json:"archived,omitempty"`
}

type atlasServer struct {
	ctrl    *controller
	root    string
	symbols []string
	roll    time.Duration
	mu      sync.Mutex
	paused  bool
	exams   map[string]*ownerExam
	started time.Time
	note    []string
}

func envInt(name string, def int) int {
	if v, err := strconv.Atoi(os.Getenv(name)); err == nil && v > 0 {
		return v
	}
	return def
}

func (s *atlasServer) logf(format string, args ...any) {
	line := time.Now().UTC().Format("2006-01-02 15:04") + " " + fmt.Sprintf(format, args...)
	log.Print(line)
	s.mu.Lock()
	s.note = append(s.note, line)
	if len(s.note) > 60 {
		s.note = s.note[len(s.note)-60:]
	}
	s.mu.Unlock()
}

func (s *atlasServer) examsPath() string { return filepath.Join(s.root, "owner-exams-v1.json") }

func (s *atlasServer) loadExams() {
	s.exams = map[string]*ownerExam{}
	var rows []*ownerExam
	if raw, err := os.ReadFile(s.examsPath()); err == nil {
		_ = json.Unmarshal(raw, &rows)
	}
	for _, r := range rows {
		if r != nil && r.Key != "" {
			s.exams[r.Key] = r
		}
	}
}

func (s *atlasServer) saveExams() {
	s.mu.Lock()
	rows := make([]*ownerExam, 0, len(s.exams))
	for _, r := range s.exams {
		rows = append(rows, r)
	}
	s.mu.Unlock()
	slices.SortFunc(rows, func(a, b *ownerExam) int { return strings.Compare(a.Key, b.Key) })
	// bounded: the newest 400 exams (archived findings of old snapshots go first)
	if len(rows) > 400 {
		slices.SortStableFunc(rows, func(a, b *ownerExam) int { return strings.Compare(b.Checked, a.Checked) })
		rows = rows[:400]
	}
	if err := saveJSON(s.examsPath(), rows); err != nil {
		s.logf("не удалось сохранить экзамены: %v", err)
	}
}

func pinnedEnd(root string) int64 {
	var stored boundaries
	if ok, err := readSmallJSON(filepath.Join(root, "window-v2.json"), &stored); ok && err == nil {
		return stored[4]
	}
	return 0
}

func (s *atlasServer) currentSymbols() []string {
	if rep := s.ctrl.snapshot().Report; rep != nil && len(rep.Symbols) > 0 {
		return rep.Symbols
	}
	return s.symbols
}

// supervise keeps the search running, rolls the snapshot and runs the owner's full-history exam.
func (s *atlasServer) supervise(ctx context.Context) {
	tick := time.NewTicker(time.Minute)
	defer tick.Stop()
	lastExam := time.Time{}
	failures := 0
	for {
		state := s.ctrl.snapshot()
		s.mu.Lock()
		paused := s.paused
		s.mu.Unlock()
		end := pinnedEnd(s.root)
		age := time.Duration(0)
		if end > 0 {
			age = time.Since(time.UnixMilli(end))
		}
		roll := end > 0 && (age >= s.roll || (state.Progress.Phase == "exhausted" && age >= 24*time.Hour))
		switch {
		case paused:
		case roll:
			s.logf("новый снимок рынка: прежний от %s", dateMS(end))
			if done := s.ctrl.stop(); done != nil {
				<-done
			}
			s.archive()
			if s.ctrl.start(s.currentSymbols(), true, false) {
				failures = 0
			}
		case !state.Running:
			if state.Error != "" {
				failures++
				s.logf("ошибка поиска (%d): %s", failures, state.Error)
				wait := time.Duration(min(failures, 6)) * 5 * time.Minute
				select {
				case <-time.After(wait):
				case <-ctx.Done():
					return
				}
			}
			if s.ctrl.start(s.currentSymbols(), false, false) {
				s.logf("поиск запущен: %s", strings.Join(s.currentSymbols(), " "))
			}
		default:
			failures = 0
		}
		if time.Since(lastExam) > 20*time.Minute {
			lastExam = time.Now()
			s.examFindings(ctx)
		}
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
		}
	}
}

// archive keeps the findings of the snapshot that is being replaced.
func (s *atlasServer) archive() {
	rep := s.ctrl.snapshot().Report
	if rep == nil {
		return
	}
	s.mu.Lock()
	for _, item := range rep.Results {
		for _, f := range item.Findings {
			if f.Preview {
				continue
			}
			key := fmt.Sprintf("%s:%s:%d", f.Symbol, f.ID, rep.Window[4])
			if e := s.exams[key]; e != nil {
				e.Archived = true
				continue
			}
			ff := f
			ff.Curve, ff.Q4Curve, ff.Folds = nil, nil, nil
			s.exams[key] = &ownerExam{Key: key, Symbol: f.Symbol, ID: f.ID, Window: rep.Window[4],
				Checked: time.Now().UTC().Format(time.RFC3339), Finding: &ff, Archived: true}
		}
	}
	s.mu.Unlock()
	s.saveExams()
}

func fullCachePath(root, symbol string) string {
	return filepath.Join(root, "full-v1", symbol+".json.gz")
}

func (s *atlasServer) fullHistory(ctx context.Context, symbol string, end int64) (*marketData, error) {
	path := fullCachePath(s.root, symbol)
	if f, err := os.Open(path); err == nil {
		var m marketData
		z, zerr := gzip.NewReader(f)
		if zerr == nil {
			zerr = json.NewDecoder(z).Decode(&m)
		}
		f.Close()
		if zerr == nil && m.Window[4] == end && len(m.Prices) > 0 {
			return &m, nil
		}
	}
	api := newBybit()
	defer api.client.CloseIdleConnections()
	if _, err := api.open(ctx); err != nil {
		return nil, err
	}
	m, _, err := loadFull(ctx, api, symbol, end)
	if err != nil {
		return nil, err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err == nil {
		_ = writeFileAtomic(path, func(w io.Writer) error {
			z := gzip.NewWriter(w)
			if err := json.NewEncoder(z).Encode(m); err != nil {
				return err
			}
			return z.Close()
		})
	}
	return m, nil
}

// examFindings replays every finding that reached the Q4 exam on its whole history (once per snapshot).
func (s *atlasServer) examFindings(ctx context.Context) {
	rep := s.ctrl.snapshot().Report
	if rep == nil {
		return
	}
	end := time.Now().UTC().Truncate(24 * time.Hour).UnixMilli()
	changed := false
	for _, item := range rep.Results {
		var m *marketData
		for _, f := range item.Findings {
			if f.Preview || ctx.Err() != nil {
				continue
			}
			key := fmt.Sprintf("%s:%s:%d", f.Symbol, f.ID, rep.Window[4])
			s.mu.Lock()
			done := s.exams[key] != nil && s.exams[key].Result != nil
			s.mu.Unlock()
			if done {
				continue
			}
			e := &ownerExam{Key: key, Symbol: f.Symbol, ID: f.ID, Window: rep.Window[4], Checked: time.Now().UTC().Format(time.RFC3339)}
			ff := f
			ff.Curve, ff.Q4Curve, ff.Folds = nil, nil, nil
			e.Finding = &ff
			if m == nil {
				var err error
				m, err = s.fullHistory(ctx, item.Symbol, end)
				if err != nil {
					e.Error = err.Error()
				}
			}
			if m != nil {
				r := examineFull(m, examSpec{Symbol: f.Symbol, ID: f.ID, Name: f.Rule.Family, Config: f.Cfg})
				r.Signals = nil
				e.Result = &r
				s.logf("%s %s · вся история: CAGR %.1f %%, кварталы %s, %s", f.Symbol, f.ID, r.CAGR, r.Positive, r.Verdict)
			}
			s.mu.Lock()
			s.exams[key] = e
			s.mu.Unlock()
			changed = true
		}
	}
	if changed {
		s.saveExams()
	}
}

type summaryFinding struct {
	ID        string      `json:"id"`
	Symbol    string      `json:"symbol"`
	Frame     int         `json:"frame"`
	Side      int         `json:"side"`
	Rule      ruleReport  `json:"rule"`
	Passed    bool        `json:"passed"`
	Outcome   string      `json:"outcome"`
	Preview   bool        `json:"preview"`
	Reasons   []string    `json:"reasons"`
	Annual    metrics     `json:"annual"`
	Quarters  [4]metrics  `json:"quarters"`
	AdjustedP float64     `json:"adjustedP"`
	Stable    int         `json:"stable"`
	Neighbors int         `json:"neighbors"`
	Owner     *examResult `json:"owner,omitempty"`
	OwnerErr  string      `json:"ownerError,omitempty"`
}

func (s *atlasServer) summary() map[string]any {
	state := s.ctrl.snapshot()
	out := map[string]any{"version": buildVersion, "running": state.Running, "archiveOnly": state.ArchiveOnly, "progress": state.Progress,
		"error": state.Error, "workers": runtime.GOMAXPROCS(0), "startedServer": s.started.UTC().Format(time.RFC3339),
		"rollDays": int(s.roll.Hours() / 24)}
	s.mu.Lock()
	out["paused"] = s.paused
	out["log"] = append([]string{}, s.note...)
	exams := map[string]*ownerExam{}
	for k, v := range s.exams {
		exams[k] = v
	}
	s.mu.Unlock()
	if rep := state.Report; rep != nil {
		out["window"] = []string{dateMS(rep.Window[0]), dateMS(rep.Window[3]), dateMS(rep.Window[4])}
		out["tested"], out["covered"], out["space"], out["pruned"], out["duplicates"] = rep.Tested, rep.Covered, rep.Space, rep.Pruned, rep.Duplicates
		rows := []map[string]any{}
		for _, item := range rep.Results {
			fs := []summaryFinding{}
			for _, f := range item.Findings {
				sf := summaryFinding{ID: f.ID, Symbol: f.Symbol, Frame: f.Frame, Side: f.Side, Rule: f.Rule, Passed: f.Passed,
					Outcome: f.Outcome, Preview: f.Preview, Reasons: f.Reasons, Annual: f.Annual, Quarters: f.Quarterly,
					AdjustedP: f.AdjustedP, Stable: f.Stable, Neighbors: f.Neighbors}
				if e := exams[fmt.Sprintf("%s:%s:%d", f.Symbol, f.ID, rep.Window[4])]; e != nil {
					sf.Owner, sf.OwnerErr = e.Result, e.Error
				}
				fs = append(fs, sf)
			}
			rows = append(rows, map[string]any{"symbol": item.Symbol, "covered": item.Search.Covered, "tested": item.Search.Tested,
				"space": item.Search.Space, "examined": item.Examined, "q4Note": item.Q4Note, "error": item.Error,
				"notice": item.Notice, "days": item.Data.Days, "findings": fs})
		}
		out["symbols"] = rows
	}
	archived := []*ownerExam{}
	for _, e := range exams {
		if e.Archived {
			archived = append(archived, e)
		}
	}
	slices.SortFunc(archived, func(a, b *ownerExam) int { return strings.Compare(b.Checked, a.Checked) })
	out["archive"] = archived[:min(len(archived), 60)]
	return out
}

func serverMain(root string) error {
	token := os.Getenv("ATLAS_TOKEN")
	if len(token) < 16 {
		return errors.New("ATLAS_TOKEN (не короче 16 символов) обязателен в режиме сервера")
	}
	archiveOnly := os.Getenv("ATLAS_ENABLE_SERVER_SEARCH") != "1"
	workers := envInt("ATLAS_WORKERS", 2)
	if archiveOnly {
		workers = 1
	}
	runtime.GOMAXPROCS(workers)
	symbols, err := parseSymbols(os.Getenv("ATLAS_SYMBOLS"))
	if err != nil {
		symbols = []string{"SOLUSDT", "MNTUSDT"}
	}
	lock, err := lockRoot(root)
	if err != nil {
		return fmt.Errorf("Atlas использует каталог данных: %w", err)
	}
	defer lock.Close()
	ctrl := &controller{cache: root, lastContact: time.Now()}
	if raw, err := os.ReadFile(filepath.Join(root, "last.json")); err == nil && len(raw) < 32<<20 {
		var report runReport
		if json.Unmarshal(raw, &report) == nil && (report.Version == buildVersion || report.Version == checkpointVersion) {
			restoreAssessments(root, &report)
			ctrl.state.Report = &report
			ctrl.state.Progress = finishedProgress(&report)
		}
	}
	if archiveOnly {
		ctrl.state.ArchiveOnly = true
		ctrl.state.Progress.Phase = "paused"
		ctrl.state.Progress.Detail = "Архив Atlas"
	}
	s := &atlasServer{ctrl: ctrl, root: root, symbols: symbols, roll: time.Duration(envInt("ATLAS_ROLL_DAYS", 30)) * 24 * time.Hour,
		started: time.Now(), paused: archiveOnly || os.Getenv("ATLAS_PAUSED") == "1"}
	s.loadExams()
	prefix := "/" + token + "/"
	inner := ctrl.handler(serverHost, prefix, func() {})
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) { _, _ = io.WriteString(w, "ok") })
	mux.HandleFunc("GET "+prefix+"api/summary", func(w http.ResponseWriter, r *http.Request) { jsonReply(w, s.summary()) })
	mux.HandleFunc("GET "+prefix+"api/exams", func(w http.ResponseWriter, r *http.Request) {
		s.mu.Lock()
		rows := make([]*ownerExam, 0, len(s.exams))
		for _, e := range s.exams {
			rows = append(rows, e)
		}
		s.mu.Unlock()
		jsonReply(w, rows)
	})
	mux.Handle(prefix, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if archiveOnly && r.Method != http.MethodGet && r.Method != http.MethodHead {
			w.Header().Set("Allow", "GET, HEAD")
			http.Error(w, "Архив Atlas доступен для чтения", http.StatusMethodNotAllowed)
			return
		}
		rest := strings.TrimPrefix(r.URL.Path, prefix)
		if r.Method == http.MethodPost {
			switch rest {
			case "api/quit":
				http.Error(w, "На сервере Atlas не выключается", http.StatusForbidden)
				return
			case "api/stop":
				s.mu.Lock()
				s.paused = true
				s.mu.Unlock()
			case "api/start", "api/examine":
				s.mu.Lock()
				s.paused = false
				s.mu.Unlock()
			}
			r.Header.Set("Origin", "http://"+serverHost)
			r.Header.Set("X-Atlas", "1")
		}
		r.Host = serverHost
		inner.ServeHTTP(w, r)
	}))
	addr := ":" + strconv.Itoa(envInt("PORT", 8080))
	srv := &http.Server{Addr: addr, Handler: mux, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second,
		WriteTimeout: 60 * time.Second, IdleTimeout: 60 * time.Second}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	if !archiveOnly {
		go s.supervise(ctx)
	}
	stopSignals := make(chan os.Signal, 1)
	ossignal.Notify(stopSignals, syscall.SIGTERM, os.Interrupt)
	go func() {
		<-stopSignals
		s.logf("остановка: сохраняется точка продолжения")
		cancel()
		if done := ctrl.stop(); done != nil {
			select {
			case <-done:
			case <-time.After(25 * time.Second):
			}
		}
		_ = srv.Close()
	}()
	if archiveOnly {
		s.logf("Atlas %s: архив результатов", buildVersion)
	} else {
		s.logf("Atlas %s на сервере: %d потоков, %d контрактов, новый снимок каждые %d дней", buildVersion, workers, len(symbols), int(s.roll.Hours()/24))
	}
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	return nil
}
