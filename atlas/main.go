package main

import (
	"context"
	"crypto/rand"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"time"
)

//go:embed web
var assets embed.FS

type uiState struct {
	Running     bool       `json:"running"`
	ArchiveOnly bool       `json:"archiveOnly,omitempty"`
	Progress    update     `json:"progress"`
	Logs        []string   `json:"logs"`
	Error       string     `json:"error,omitempty"`
	Report      *runReport `json:"report,omitempty"`
}

type controller struct {
	mu          sync.Mutex
	state       uiState
	cancel      context.CancelFunc
	done        chan struct{}
	cache       string
	lastContact time.Time
}

func finishedProgress(r *runReport) update {
	if r.Tested == 0 && r.Covered == 0 {
		return update{Phase: "unavailable", Detail: "Поиск не выполнен · проверьте сведения по контрактам ниже"}
	}
	return update{Phase: "paused", Detail: "Точка поиска сохранена", Done: r.Covered}
}

func (a *controller) contact() {
	a.mu.Lock()
	a.lastContact = time.Now()
	a.mu.Unlock()
}

func (a *controller) snapshot() uiState {
	a.mu.Lock()
	defer a.mu.Unlock()
	state := a.state
	state.Logs = append([]string{}, state.Logs...)
	return state
}

func (a *controller) start(symbols []string, refresh, audit bool) bool {
	a.mu.Lock()
	if a.state.Running {
		a.mu.Unlock()
		return false
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	a.cancel, a.done = cancel, done
	initial := uiState{Running: true, Logs: []string{}, Progress: update{Phase: "data", Detail: "Подготовка данных"}}
	if audit {
		initial.Report = a.state.Report
		initial.Progress = update{Phase: "audit", Detail: "Подготовка расчёта Q4"}
	}
	a.state = initial
	a.mu.Unlock()
	go func() {
		defer close(done)
		defer cancel()
		publish := func(r *runReport, p update) {
			a.mu.Lock()
			defer a.mu.Unlock()
			if r != nil {
				a.state.Report = r
			}
			if a.state.Progress.Phase != "pausing" {
				a.state.Progress = p
			}
		}
		note := func(s string) {
			a.mu.Lock()
			defer a.mu.Unlock()
			a.state.Logs = append(a.state.Logs, s)
			if len(a.state.Logs) > 120 {
				a.state.Logs = append([]string(nil), a.state.Logs[len(a.state.Logs)-120:]...)
			}
		}
		opts := campaignOptions{symbols: symbols, root: a.cache, workers: runtime.GOMAXPROCS(0), refresh: refresh, audit: audit}
		r, err := startCampaign(ctx, opts, publish, note)
		if r != nil {
			if saveErr := saveJSON(filepath.Join(a.cache, "last.json"), r); saveErr != nil {
				note("Не удалось сохранить отчёт: " + saveErr.Error())
			}
		}
		a.mu.Lock()
		defer a.mu.Unlock()
		a.state.Running = false
		a.cancel = nil
		if r != nil {
			a.state.Report = r
		}
		switch {
		case err != nil && !errors.Is(err, context.Canceled):
			a.state.Error = err.Error()
		case r == nil:
			a.state.Progress = update{Phase: "paused", Detail: "Поиск приостановлен"}
		default:
			a.state.Progress = finishedProgress(r)
			if audit && ctx.Err() == nil && r.Covered > 0 {
				a.state.Progress = update{Phase: "paused", Detail: "Экзамен завершён", Done: r.Covered}
			}
		}
	}()
	return true
}

func (a *controller) stop() <-chan struct{} {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.cancel != nil {
		a.state.Progress = update{Phase: "pausing", Detail: "Сохраняется точка продолжения"}
		a.cancel()
	}
	return a.done
}

func (a *controller) idle(timeout time.Duration) bool {
	a.mu.Lock()
	defer a.mu.Unlock()
	return !a.state.Running && time.Since(a.lastContact) > timeout
}

func jsonReply(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	enc := json.NewEncoder(w)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(v)
}

func (a *controller) handler(host, prefix string, quit func()) http.Handler {
	m := http.NewServeMux()
	web, _ := fs.Sub(assets, "web")
	m.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		data, _ := fs.ReadFile(web, "index.html")
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Content-Language", "ru")
		_, _ = w.Write(data)
	})
	for _, name := range []string{"app.js", "style.css"} {
		m.HandleFunc("GET /"+name, func(w http.ResponseWriter, r *http.Request) {
			data, _ := fs.ReadFile(web, name)
			if strings.HasSuffix(name, ".js") {
				w.Header().Set("Content-Type", "text/javascript; charset=utf-8")
			} else {
				w.Header().Set("Content-Type", "text/css; charset=utf-8")
			}
			_, _ = w.Write(data)
		})
	}
	m.HandleFunc("GET /api/state", func(w http.ResponseWriter, r *http.Request) { jsonReply(w, a.snapshot()) })
	m.HandleFunc("POST /api/start", func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Symbols string
			Refresh bool
		}
		decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 16384))
		if decoder.Decode(&body) != nil {
			http.Error(w, "Некорректный ввод", 400)
			return
		}
		symbols, err := parseSymbols(body.Symbols)
		if err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		if !a.start(symbols, body.Refresh, false) {
			http.Error(w, "Поиск уже выполняется", 409)
			return
		}
		w.WriteHeader(http.StatusAccepted)
	})
	m.HandleFunc("POST /api/examine", func(w http.ResponseWriter, r *http.Request) {
		rep := a.snapshot().Report
		if rep == nil || rep.Tested == 0 {
			http.Error(w, "Сначала выполните поиск", 409)
			return
		}
		if !a.start(rep.Symbols, false, true) {
			http.Error(w, "Приостановите поиск перед экзаменом", 409)
			return
		}
		w.WriteHeader(http.StatusAccepted)
	})
	m.HandleFunc("POST /api/stop", func(w http.ResponseWriter, r *http.Request) { a.stop(); w.WriteHeader(http.StatusAccepted) })
	m.HandleFunc("POST /api/quit", func(w http.ResponseWriter, r *http.Request) {
		a.stop()
		w.WriteHeader(http.StatusAccepted)
		quit()
	})
	m.HandleFunc("GET /api/report.json", func(w http.ResponseWriter, r *http.Request) {
		rep := a.snapshot().Report
		if rep == nil {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Disposition", "attachment; filename=Bybit_Atlas_Result.json")
		jsonReply(w, rep)
	})
	m.HandleFunc("GET /api/pine/{id}", func(w http.ResponseWriter, r *http.Request) {
		rep := a.snapshot().Report
		if rep != nil {
			for _, item := range rep.Results {
				for _, f := range item.Findings {
					if f.ID != r.PathValue("id") || f.Preview {
						continue
					}
					w.Header().Set("Content-Type", "text/plain; charset=utf-8")
					w.Header().Set("Content-Disposition", "attachment; filename="+pineName(f))
					_, _ = io.WriteString(w, pine(f, rep.Window))
					return
				}
			}
		}
		http.NotFound(w, r)
	})
	scoped := http.StripPrefix(strings.TrimSuffix(prefix, "/"), m)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != host || !strings.HasPrefix(r.URL.Path, prefix) {
			http.NotFound(w, r)
			return
		}
		if r.Method == "POST" && (r.Header.Get("Origin") != "http://"+host || r.Header.Get("X-Atlas") != "1") {
			http.Error(w, "Invalid origin", http.StatusForbidden)
			return
		}
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("X-Atlas-Version", buildVersion)
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
		a.contact()
		scoped.ServeHTTP(w, r)
	})
}

func lockRoot(root string) (*os.File, error) {
	if err := os.MkdirAll(root, 0700); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(filepath.Join(root, "atlas-v2.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	if err := tryLock(f); err != nil {
		f.Close()
		return nil, err
	}
	return f, nil
}

func attachDesktop(cache string, only bool) error {
	var active string
	found, err := readSmallJSON(filepath.Join(cache, "active-v2.json"), &active)
	if !found || err != nil {
		return errors.New("Atlas уже запущен")
	}
	local, err := url.Parse(active)
	if err != nil || local.Scheme != "http" || local.Hostname() != "127.0.0.1" || local.Port() == "" ||
		local.User != nil || len(local.Path) != 50 || !strings.HasSuffix(local.Path, "/") {
		return errors.New("Atlas уже запущен")
	}
	probe := &http.Client{Timeout: time.Second}
	response, err := probe.Get(active + "api/state")
	if err != nil {
		return errors.New("Atlas уже запущен")
	}
	response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return errors.New("Atlas уже запущен")
	}
	if response.Header.Get("X-Atlas-Version") != buildVersion {
		return errors.New("Уже открыт прежний Atlas. Нажмите «Выход» в его окне и запустите новый Atlas")
	}
	if only {
		fmt.Println(active)
		return nil
	}
	return openWindow(active, cache)
}

func startDesktop(cache string, only bool) error {
	lock, err := lockRoot(cache)
	if err != nil {
		return attachDesktop(cache, only)
	}
	defer lock.Close()
	if err := rememberLegacy(cache); err != nil {
		return err
	}
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return err
	}
	defer listener.Close()
	key := make([]byte, 24)
	if _, err := rand.Read(key); err != nil {
		return err
	}
	prefix := "/" + hex.EncodeToString(key) + "/"
	host := listener.Addr().String()
	ctrl := &controller{cache: cache, lastContact: time.Now()}
	if raw, err := os.ReadFile(filepath.Join(cache, "last.json")); err == nil && len(raw) < 32<<20 {
		var report runReport
		if json.Unmarshal(raw, &report) == nil {
			switch report.Version {
			case buildVersion, "2.1.0", checkpointVersion:
				restoreAssessments(cache, &report)
				ctrl.state.Report = &report
				ctrl.state.Progress = finishedProgress(&report)
			}
		}
	}
	requestStop := make(chan struct{}, 1)
	stop := func() {
		select {
		case requestStop <- struct{}{}:
		default:
		}
	}
	srv := &http.Server{Handler: ctrl.handler(host, prefix, stop), ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout: 15 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: 45 * time.Second,
		ErrorLog: log.New(io.Discard, "", 0)}
	ended := make(chan error, 1)
	go func() { ended <- srv.Serve(listener) }()
	url := "http://" + host + prefix
	activePath := filepath.Join(cache, "active-v2.json")
	if err := saveJSON(activePath, url); err != nil {
		_ = srv.Close()
		return err
	}
	defer os.Remove(activePath)
	if only {
		fmt.Println(url)
	} else if err := openWindow(url, cache); err != nil {
		_ = srv.Close()
		return err
	}
	tick := time.NewTicker(30 * time.Second)
	defer tick.Stop()
	for {
		select {
		case err := <-ended:
			if errors.Is(err, http.ErrServerClosed) {
				return nil
			}
			return err
		case <-tick.C:
			if !ctrl.idle(10 * time.Minute) {
				continue
			}
		case <-requestStop:
		}
		if done := ctrl.stop(); done != nil {
			<-done
		}
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		err = srv.Shutdown(ctx)
		cancel()
		return err
	}
}

func appMain() error {
	cli := flag.String("cli", "", "Прогон указанных тикеров из командной строки")
	cache := flag.String("cache", "", "Каталог снимков Bybit")
	replay := flag.String("replay", "", "Дата UTC снимка в формате ГГГГ-ММ-ДД (CLI)")
	out := flag.String("out", "", "Путь к отчёту JSON (CLI)")
	pineDir := flag.String("pine-dir", "", "Каталог экспорта Pine (CLI)")
	budget := flag.Int("budget", budgetPerSymbol, "Конфигураций на контракт для CLI")
	workers := flag.Int("workers", runtime.GOMAXPROCS(0), "Число вычислительных потоков для CLI")
	serveOnly := flag.Bool("serve-only", false, "Запустить локальный интерфейс без открытия окна")
	server := flag.Bool("server", false, "Сервер архива Atlas (ATLAS_TOKEN)")
	examSpecs := flag.String("exam", "", "Экзамен на всей истории: JSON со списком конфигураций (exam.go)")
	dataDir := flag.String("data", "", "Каталог для свечей экзамена (CLI)")
	tmDates := flag.String("timemachine", "", "Машина времени: даты ГГГГ-ММ-ДД через запятую (timemachine.go)")
	tmSymbols := flag.String("tm-symbols", "", "Тикеры машины времени")
	tmRandom := flag.Int("tm-random", 200, "Случайных конфигураций на дату для сравнения")
	tmFrom := flag.String("tm-from", "", "История не раньше этой даты ГГГГ-ММ-ДД (машина времени, экзамен)")
	flag.Parse()
	root := *cache
	if root == "" {
		if d, err := os.UserCacheDir(); err == nil {
			root = filepath.Join(d, "BybitAtlas")
		} else {
			return err
		}
	}
	if *tmFrom != "" {
		d, err := time.Parse("2006-01-02", *tmFrom)
		if err != nil {
			return err
		}
		historyFrom = d.UnixMilli()
	}
	if *tmDates != "" {
		return timeMachineMain(*tmDates, *tmSymbols, *budget, min(*workers, runtime.GOMAXPROCS(0)), *tmRandom, *out)
	}
	if *examSpecs != "" {
		return examMain(*examSpecs, *out, *dataDir)
	}
	if *server {
		return serverMain(root)
	}
	if *cli == "" {
		return startDesktop(root, *serveOnly)
	}
	symbols, err := parseSymbols(*cli)
	if err != nil {
		return err
	}
	lock, err := lockRoot(root)
	if err != nil {
		return fmt.Errorf("Atlas использует каталог данных: %w", err)
	}
	defer lock.Close()
	if *budget < 1 || *budget > spaceSize() || *workers < 1 {
		return errors.New("число конфигураций или потоков вне допустимого диапазона")
	}
	opts := runOptions{symbols: symbols, budget: *budget, workers: min(*workers, runtime.GOMAXPROCS(0)), cache: root}
	if *replay != "" {
		opts.replayDate, err = time.Parse("2006-01-02", *replay)
		if err != nil {
			return err
		}
	}
	r, err := run(context.Background(), opts, func(p update) {
		if p.Phase != "search" {
			fmt.Fprintf(os.Stderr, "%s %s\n", p.Symbol, p.Detail)
		}
	}, func(s string) { fmt.Fprintln(os.Stderr, s) })
	if err != nil {
		return err
	}
	if *out != "" {
		if err := saveJSON(*out, r); err != nil {
			return err
		}
	} else {
		enc := json.NewEncoder(os.Stdout)
		if err := enc.Encode(r); err != nil {
			return err
		}
	}
	if *pineDir != "" {
		for _, row := range r.Results {
			for _, f := range row.Findings {
				name := filepath.Join(*pineDir, pineName(f))
				if err := writeFileAtomic(name, func(w io.Writer) error { _, err := io.WriteString(w, pine(f, r.Window)); return err }); err != nil {
					return err
				}
			}
		}
	}
	return nil
}

func main() {
	if err := appMain(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		if flag.Lookup("cli") != nil && flag.Lookup("cli").Value.String() == "" {
			showError(err.Error())
		}
		os.Exit(1)
	}
}
