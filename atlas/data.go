package main

import (
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	barMS      = int64(baseMinutes * 60 * 1000)
	hourMS     = int64(60 * 60 * 1000)
	dayMS      = 24 * hourMS
	cacheV     = 3
	candleMax  = 1000
	barsPerDay = 1440 / baseMinutes
)

var symbolPattern = regexp.MustCompile(`^[A-Z0-9]{1,22}USDT$`)

var tickerAliases = map[string]string{
	"BITCOINUSDT": "BTCUSDT", "ETHEREUMUSDT": "ETHUSDT", "SOLANAUSDT": "SOLUSDT",
	"MANTLEUSDT": "MNTUSDT", "GOLDUSDT": "XAUUSDT", "RAYUSDT": "RAYDIUMUSDT",
	"PEPEUSDT": "1000PEPEUSDT", "BONKUSDT": "1000BONKUSDT",
}

type boundaries [5]int64

func window(asOf time.Time) boundaries {
	asOf = asOf.UTC().Truncate(24 * time.Hour)
	var b boundaries
	for i := range b {
		m := time.Date(asOf.Year(), asOf.Month()-time.Month(12-i*3), 1, 0, 0, 0, 0, time.UTC)
		lastDay := m.AddDate(0, 1, -1).Day()
		b[i] = m.AddDate(0, 0, min(asOf.Day(), lastDay)-1).UnixMilli()
	}
	return b
}

func dateMS(ms int64) string { return time.UnixMilli(ms).UTC().Format("2006-01-02") }
func timeMS(ms int64) string { return time.UnixMilli(ms).UTC().Format("2006-01-02 15:04 UTC") }

func parseSymbols(raw string) ([]string, error) {
	var symbols []string
	for _, part := range strings.FieldsFunc(strings.ToUpper(raw), func(r rune) bool {
		return strings.ContainsRune(" ,;\t\r\n", r)
	}) {
		part = strings.TrimSuffix(strings.ReplaceAll(strings.ReplaceAll(part, "/", ""), "-", ""), ".P")
		part = strings.TrimPrefix(part, "BYBIT:")
		if !strings.HasSuffix(part, "USDT") {
			part += "USDT"
		}
		if alias, ok := tickerAliases[part]; ok {
			part = alias
		}
		if !symbolPattern.MatchString(part) {
			return nil, fmt.Errorf("не удалось распознать тикер %q", part)
		}
		if !slices.Contains(symbols, part) {
			symbols = append(symbols, part)
		}
	}
	if len(symbols) == 0 {
		return nil, errors.New("введите хотя бы один тикер")
	}
	return symbols, nil
}

type candle struct {
	T                int64
	O, H, L, C, V, Q float64
}

type funding struct {
	T    int64
	Rate float64
}

type marketData struct {
	Version, FundingMinutes int
	Symbol, Source          string
	Window                  boundaries
	AvailableFrom           int64
	FirstTrade              int64
	Tick                    float64
	Prices, Marks           []candle
	Rates                   []funding
}

func (m *marketData) start() int64 { return max(m.Window[0], m.AvailableFrom) }

func (m *marketData) firstTrainingQuarter() int {
	for q, day := range m.Window {
		if m.start() <= day {
			return q
		}
	}
	return len(m.Window)
}

type dataSummary struct {
	Source        string         `json:"source"`
	Bars          int            `json:"bars"`
	MarkBars      int            `json:"markBars"`
	FundingEvents int            `json:"fundingEvents"`
	FundingGaps   map[string]int `json:"fundingGaps"`
	Cache         bool           `json:"cache"`
	SHA256        string         `json:"sha256"`
	Seconds       float64        `json:"seconds"`
	AvailableFrom int64          `json:"availableFrom,omitempty"`
	FirstTrade    int64          `json:"firstTrade,omitempty"`
	Days          int            `json:"days"`
	Partial       bool           `json:"partial"`
}

type apiResponse struct {
	Code    int             `json:"retCode"`
	Message string          `json:"retMsg"`
	Result  json.RawMessage `json:"result"`
	Time    int64           `json:"time"`
}

type bybitAPIError struct {
	code    int
	message string
}

func (e *bybitAPIError) Error() string { return fmt.Sprintf("код %d (%s)", e.code, e.message) }

var errUnknownContract = errors.New("Действующий USDT-перпетуал с этим тикером не найден на Bybit")

type bybit struct {
	client *http.Client
	base   string
}

func newBybit() *bybit {
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.MaxIdleConnsPerHost = 12
	transport.MaxConnsPerHost = 12
	transport.DialContext = (&net.Dialer{Timeout: 7 * time.Second, KeepAlive: 30 * time.Second}).DialContext
	return &bybit{client: &http.Client{Transport: transport, Timeout: 20 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}}}
}

// bybitBases: the public hosts, or ATLAS_BYBIT_BASE (the trading server's relay for research runners that
// Bybit blocks; its token goes in X-Lab-Token from ATLAS_BYBIT_TOKEN).
func bybitBases() []string {
	if base := os.Getenv("ATLAS_BYBIT_BASE"); base != "" {
		return []string{strings.TrimSuffix(base, "/")}
	}
	return []string{"https://api.bytick.com", "https://api.bybit.com"}
}

func (a *bybit) open(ctx context.Context) (time.Time, error) {
	var problems []string
	for _, base := range bybitBases() {
		a.base = base
		result, err := a.request(ctx, "time", nil)
		if err == nil && result.Time >= 1577836800000 {
			return time.UnixMilli(result.Time).UTC(), nil
		}
		problems = append(problems, fmt.Sprintf("%s: %v", base, err))
		if ctx.Err() != nil {
			break
		}
	}
	return time.Time{}, fmt.Errorf("часы Bybit недоступны (%s)", strings.Join(problems, "; "))
}

func (a *bybit) request(ctx context.Context, path string, params url.Values) (apiResponse, error) {
	var prior error
	for attempt := 0; attempt < 5; attempt++ {
		reply, retry, err := a.requestOnce(ctx, path, params)
		if err == nil {
			return reply, nil
		}
		prior = err
		if !retry || attempt == 4 {
			break
		}
		select {
		case <-time.After(time.Duration(1<<attempt) * 420 * time.Millisecond):
		case <-ctx.Done():
			return apiResponse{}, ctx.Err()
		}
	}
	return apiResponse{}, fmt.Errorf("Bybit %s: %w", path, prior)
}

func (a *bybit) requestOnce(ctx context.Context, path string, params url.Values) (apiResponse, bool, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, a.base+"/v5/market/"+path+"?"+params.Encode(), nil)
	if err != nil {
		return apiResponse{}, false, err
	}
	req.Header.Set("User-Agent", "BybitAtlas/1.0")
	if token := os.Getenv("ATLAS_BYBIT_TOKEN"); token != "" {
		req.Header.Set("X-Lab-Token", token)
	}
	req.Header.Set("Accept", "application/json")
	res, err := a.client.Do(req)
	if err != nil {
		return apiResponse{}, ctx.Err() == nil, err
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return apiResponse{}, res.StatusCode == 408 || res.StatusCode == 429 || res.StatusCode >= 500, fmt.Errorf("HTTP %d", res.StatusCode)
	}
	var v apiResponse
	if err := json.NewDecoder(io.LimitReader(res.Body, 4<<20)).Decode(&v); err != nil {
		return apiResponse{}, true, err
	}
	if v.Code != 0 {
		retry := v.Code == 10000 || v.Code == 10006 || v.Code == 10016 || v.Code == 10429
		return apiResponse{}, retry, &bybitAPIError{code: v.Code, message: v.Message}
	}
	if len(v.Result) == 0 {
		return apiResponse{}, true, errors.New("пустой ответ API")
	}
	return v, false, nil
}

func symbolQuery(symbol string) url.Values {
	return url.Values{"symbol": {symbol}, "category": {"linear"}}
}

func finite(x float64) bool { return !math.IsInf(x, 0) && !math.IsNaN(x) }

func (a *bybit) instrument(ctx context.Context, symbol string) (float64, int, int64, error) {
	reply, err := a.request(ctx, "instruments-info", symbolQuery(symbol))
	if err != nil {
		var serviceErr *bybitAPIError
		if errors.As(err, &serviceErr) && serviceErr.code == 10001 {
			return 0, 0, 0, errUnknownContract
		}
		return 0, 0, 0, err
	}
	var parsed struct {
		List []struct {
			Symbol, ContractType, Status, QuoteCoin, SettleCoin, LaunchTime string
			FundingInterval                                                 int
			PriceFilter                                                     struct{ TickSize string }
		}
	}
	if err := json.Unmarshal(reply.Result, &parsed); err != nil {
		return 0, 0, 0, err
	}
	for _, v := range parsed.List {
		if v.Symbol != symbol || v.ContractType != "LinearPerpetual" || v.QuoteCoin != "USDT" || v.SettleCoin != "USDT" || v.Status != "Trading" {
			continue
		}
		tick, e1 := strconv.ParseFloat(v.PriceFilter.TickSize, 64)
		launch, e2 := strconv.ParseInt(v.LaunchTime, 10, 64)
		if e1 != nil || e2 != nil || !finite(tick) || tick <= 0 || launch <= 0 || v.FundingInterval < 15 || v.FundingInterval%15 != 0 || v.FundingInterval > 480 {
			return 0, 0, 0, errors.New("Bybit вернул неполную спецификацию контракта")
		}
		return tick, v.FundingInterval, launch, nil
	}
	return 0, 0, 0, errUnknownContract
}

func (c candle) valid(mark bool) bool {
	return c.T%barMS == 0 && c.L > 0 && finite(c.H) &&
		c.H >= max(c.O, c.C) && c.L <= min(c.O, c.C) &&
		(mark || (finite(c.V) && finite(c.Q) && c.V >= 0 && c.Q >= 0 && (c.V == 0) == (c.Q == 0)))
}

func parseCandle(raw []string, mark bool) (c candle, err error) {
	needed := 7
	if mark {
		needed = 5
	}
	if len(raw) < needed {
		return c, errors.New("неполная свеча")
	}
	c.T, err = strconv.ParseInt(raw[0], 10, 64)
	if err != nil {
		return c, err
	}
	fields := []*float64{&c.O, &c.H, &c.L, &c.C, &c.V, &c.Q}
	for i := range fields[:needed-1] {
		*fields[i], err = strconv.ParseFloat(raw[i+1], 64)
		if err != nil {
			return c, err
		}
	}
	if !c.valid(mark) {
		return c, fmt.Errorf("некорректная свеча %s", timeMS(c.T))
	}
	return c, nil
}

func (a *bybit) candlePage(ctx context.Context, symbol, path string, first, end int64) ([]candle, error) {
	q := symbolQuery(symbol)
	q.Set("interval", strconv.Itoa(baseMinutes))
	q.Set("limit", strconv.FormatInt((end-first)/barMS, 10))
	q.Set("start", strconv.FormatInt(first, 10))
	q.Set("end", strconv.FormatInt(end-1, 10))
	reply, err := a.request(ctx, path, q)
	if err != nil {
		return nil, err
	}
	var parsed struct {
		Symbol, Category string
		List             [][]string
	}
	if err = json.Unmarshal(reply.Result, &parsed); err != nil {
		return nil, err
	}
	if parsed.Symbol != symbol || parsed.Category != "linear" {
		return nil, errors.New("ответ свечей относится к другому контракту")
	}
	result := make([]candle, 0, len(parsed.List))
	for _, raw := range parsed.List {
		row, err := parseCandle(raw, path == "mark-price-kline")
		if err != nil {
			return nil, err
		}
		if row.T >= first && row.T < end {
			result = append(result, row)
		}
	}
	return result, nil
}

type span struct{ start, end int }

func missing(rows []candle, limit int) []span {
	var out []span
	for i := 0; i < len(rows); {
		if rows[i].T != 0 {
			i++
			continue
		}
		j := i + 1
		for j < len(rows) && j-i < limit && rows[j].T == 0 {
			j++
		}
		out = append(out, span{i, j})
		i = j
	}
	return out
}

func (a *bybit) candles(ctx context.Context, symbol, path string, b boundaries, prior []candle) ([]candle, error) {
	rows := make([]candle, int((b[4]-b[0])/barMS))
	for _, r := range prior {
		if r.T >= b[0] && r.T < b[4] {
			rows[(r.T-b[0])/barMS] = r
		}
	}
	for round := range 3 {
		limit := candleMax
		if round > 0 {
			limit = 64
		}
		gaps := missing(rows, limit)
		if len(gaps) == 0 {
			return rows, nil
		}
		ctxRound, cancel := context.WithCancel(ctx)
		jobs := make(chan span, len(gaps))
		for _, g := range gaps {
			jobs <- g
		}
		close(jobs)
		var wg sync.WaitGroup
		var once sync.Once
		var firstErr error
		for range min(5, len(gaps)) {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for g := range jobs {
					if ctxRound.Err() != nil {
						return
					}
					start, end := b[0]+int64(g.start)*barMS, b[0]+int64(g.end)*barMS
					chunk, err := a.candlePage(ctxRound, symbol, path, start, end)
					if err == nil {
						for _, c := range chunk {
							idx := int((c.T - b[0]) / barMS)
							if rows[idx].T != 0 && rows[idx] != c {
								err = fmt.Errorf("противоречивые дубликаты %s", timeMS(c.T))
								break
							}
							rows[idx] = c
						}
					}
					if err != nil {
						once.Do(func() { firstErr = err; cancel() })
						return
					}
				}
			}()
		}
		wg.Wait()
		cancel()
		if firstErr != nil {
			return nil, firstErr
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
	}
	if gaps := missing(rows, len(rows)); len(gaps) > 0 {
		count := 0
		for _, gap := range gaps {
			count += gap.end - gap.start
		}
		return nil, fmt.Errorf("%s: отсутствуют %d свечей, первый пропуск %s (%d свечей подряд)", path, count, timeMS(b[0]+int64(gaps[0].start)*barMS), gaps[0].end-gaps[0].start)
	}
	return rows, nil
}

func (a *bybit) getFunding(ctx context.Context, symbol string, start, end int64) ([]funding, error) {
	acc := make(map[int64]funding)
	for cursor := end; cursor >= start; {
		q := symbolQuery(symbol)
		q.Set("limit", "200")
		q.Set("startTime", strconv.FormatInt(start, 10))
		q.Set("endTime", strconv.FormatInt(cursor, 10))
		reply, err := a.request(ctx, "funding/history", q)
		if err != nil {
			return nil, err
		}
		var parsed struct {
			Category string
			List     []struct{ Symbol, FundingRate, FundingRateTimestamp string }
		}
		if err = json.Unmarshal(reply.Result, &parsed); err != nil {
			return nil, err
		}
		if parsed.Category != "linear" {
			return nil, errors.New("неожиданная категория funding")
		}
		if len(parsed.List) == 0 {
			break
		}
		oldest := cursor + 1
		for _, raw := range parsed.List {
			t, e1 := strconv.ParseInt(raw.FundingRateTimestamp, 10, 64)
			r, e2 := strconv.ParseFloat(raw.FundingRate, 64)
			if e1 != nil || e2 != nil || raw.Symbol != symbol || t < start || t > cursor || t%barMS != 0 || !finite(r) || math.Abs(r) >= 1 {
				return nil, fmt.Errorf("некорректная запись funding %s", raw.FundingRateTimestamp)
			}
			f := funding{T: t, Rate: r}
			if last, ok := acc[t]; ok && last != f {
				return nil, fmt.Errorf("конфликт funding за %s", timeMS(t))
			}
			acc[t] = f
			oldest = min(oldest, t)
		}
		if oldest > cursor {
			return nil, errors.New("пагинация funding не продвинулась")
		}
		cursor = oldest - 1
		if len(parsed.List) < 200 {
			break
		}
	}
	rates := make([]funding, 0, len(acc))
	for _, r := range acc {
		rates = append(rates, r)
	}
	slices.SortFunc(rates, func(x, y funding) int {
		if x.T < y.T {
			return -1
		}
		if x.T > y.T {
			return 1
		}
		return 0
	})
	return rates, nil
}

func validFundingGap(gap int64) bool {
	return gap == barMS || gap == 2*barMS || gap == hourMS || gap == 2*hourMS || gap == 4*hourMS || gap == 8*hourMS
}

func (m *marketData) fundingQuality() (map[string]int, error) {
	r := m.Rates
	if len(r) < 2 || r[0].T > m.start() || m.start()-r[0].T > 8*hourMS ||
		r[len(r)-1].T > m.Window[4] || m.Window[4]-r[len(r)-1].T >= int64(m.FundingMinutes)*60000 {
		return nil, errors.New("Bybit вернул неполную историю ставок финансирования")
	}
	hist := make(map[string]int)
	for i, f := range r {
		if !finite(f.Rate) || math.Abs(f.Rate) >= 1 || f.T%barMS != 0 || f.T < m.start()-8*hourMS || f.T > m.Window[4] {
			return nil, errors.New("некорректная запись funding")
		}
		if i == 0 {
			continue
		}
		gap := f.T - r[i-1].T
		if !validFundingGap(gap) {
			return nil, fmt.Errorf("неподтверждённый интервал funding %s → %s", timeMS(r[i-1].T), timeMS(f.T))
		}
		if i >= 2 && i+1 < len(r) {
			prev, next := r[i-1].T-r[i-2].T, r[i+1].T-f.T
			if prev == next && gap > prev {
				return nil, fmt.Errorf("возможен пропуск funding между %s и %s", timeMS(r[i-1].T), timeMS(f.T))
			}
		}
		unit := fmt.Sprintf("%dч", gap/hourMS)
		if gap < hourMS {
			unit = fmt.Sprintf("%dм", gap/60000)
		}
		hist[unit]++
	}
	return hist, nil
}

func (m *marketData) validate() (map[string]int, error) {
	if m.Version != cacheV || !symbolPattern.MatchString(m.Symbol) || m.Tick <= 0 || !finite(m.Tick) ||
		m.FundingMinutes < 15 || m.FundingMinutes > 480 || m.FundingMinutes%15 != 0 ||
		m.Window != window(time.UnixMilli(m.Window[4])) || m.start()%dayMS != 0 ||
		(m.start() != m.Window[0] && (m.FirstTrade <= m.Window[0] || m.FirstTrade > m.start())) {
		return nil, errors.New("несовместимый снимок истории")
	}
	expected := int((m.Window[4] - m.start()) / barMS)
	if expected <= 0 || len(m.Prices) != expected || len(m.Marks) != expected {
		return nil, fmt.Errorf("ожидалось %d свечей обоих типов", expected)
	}
	for i, p := range m.Prices {
		t := m.start() + int64(i)*barMS
		if p.T != t || m.Marks[i].T != t || !p.valid(false) || !m.Marks[i].valid(true) {
			return nil, fmt.Errorf("несовпадение календаря свечей %s", timeMS(t))
		}
	}
	return m.fundingQuality()
}

func cachePath(root, symbol string) string { return filepath.Join(root, symbol+".json.gz") }

func readCache(root, symbol string) (*marketData, string) {
	f, err := os.Open(cachePath(root, symbol))
	if err != nil {
		return nil, ""
	}
	defer f.Close()
	g, err := gzip.NewReader(f)
	if err != nil {
		return nil, ""
	}
	defer g.Close()
	raw, err := io.ReadAll(io.LimitReader(g, 32<<20))
	if err != nil {
		return nil, ""
	}
	var m marketData
	if json.Unmarshal(raw, &m) != nil || m.Symbol != symbol {
		return nil, ""
	}
	if m.Version == 2 && m.AvailableFrom == 0 && m.FirstTrade == 0 {
		m.Version = cacheV
	}
	if _, err := m.validate(); err != nil {
		return nil, ""
	}
	hash := sha256.Sum256(raw)
	return &m, hex.EncodeToString(hash[:])
}

func writeFileAtomic(path string, write func(io.Writer) error) error {
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	f, err := os.CreateTemp(dir, ".atlas-")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if err = write(f); err == nil {
		err = f.Sync()
	}
	if closeErr := f.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return err
	}
	return os.Rename(f.Name(), path)
}

func writeCache(root string, m *marketData) (string, error) {
	raw, err := json.Marshal(m)
	if err != nil {
		return "", err
	}
	hash := sha256.Sum256(raw)
	value := hex.EncodeToString(hash[:])
	err = writeFileAtomic(cachePath(root, m.Symbol), func(w io.Writer) error {
		g := gzip.NewWriter(w)
		_, err := g.Write(raw)
		closeErr := g.Close()
		if err != nil {
			return err
		}
		return closeErr
	})
	return value, err
}

// Find real candle coverage because launchTime alone can predate trades or change
// during a contract migration. Only complete UTC days enter the simulator.
func (a *bybit) availableHistory(ctx context.Context, symbol string, b boundaries, launch int64) (int64, int64, error) {
	if launch <= b[0] {
		return b[0], 0, nil
	}
	early, err := a.candlePage(ctx, symbol, "kline", b[0], b[0]+dayMS)
	if err != nil {
		return 0, 0, err
	}
	if slices.ContainsFunc(early, func(c candle) bool { return c.T == b[0] }) {
		return b[0], 0, nil
	}
	from := max(b[0], (launch/dayMS)*dayMS)
	until := min(b[4], from+3*dayMS)
	if until <= from {
		return b[4], 0, nil
	}
	first := func(path string) (int64, error) {
		bars, err := a.candlePage(ctx, symbol, path, from, until)
		if err != nil {
			return 0, err
		}
		e := until
		for _, bar := range bars {
			e = min(e, bar.T)
		}
		return e, nil
	}
	trading, err := first("kline")
	if err != nil || trading == until {
		return b[4], 0, err
	}
	mark, err := first("mark-price-kline")
	if err != nil || mark == until {
		return b[4], trading, err
	}
	completeDay := ((max(trading, mark) + dayMS - 1) / dayMS) * dayMS
	return completeDay, trading, nil
}

func (a *bybit) load(ctx context.Context, root, symbol string, b boundaries, log func(string)) (*marketData, dataSummary, error) {
	started := time.Now()
	old, hash := readCache(root, symbol)
	if old != nil && old.Window == b {
		hist, _ := old.fundingQuality()
		return old, old.summary(hist, hash, true, time.Since(started)), nil
	}
	tick, freq, launch, err := a.instrument(ctx, symbol)
	if err != nil {
		return nil, dataSummary{}, err
	}
	from, listing, err := a.availableHistory(ctx, symbol, b, launch)
	if err != nil {
		return nil, dataSummary{}, err
	}
	if from > b[1] {
		return nil, dataSummary{Source: a.base, AvailableFrom: from, FirstTrade: listing, Partial: true}, nil
	}
	if from > b[0] {
		log(fmt.Sprintf("%s · полные торговые дни с %s", symbol, dateMS(from)))
	}
	m := &marketData{Version: cacheV, Symbol: symbol, Tick: tick, FundingMinutes: freq, Source: a.base,
		Window: b, AvailableFrom: from, FirstTrade: listing}
	requestWindow := b
	requestWindow[0] = from
	var p, marks []candle
	if old != nil {
		p, marks = old.Prices, old.Marks
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	var wg sync.WaitGroup
	var firstErr error
	var once sync.Once
	record := func(err error) {
		if err != nil {
			once.Do(func() { firstErr = err; cancel() })
		}
	}
	wg.Add(1)
	go func() {
		defer wg.Done()
		var err error
		m.Prices, err = a.candles(ctx, symbol, "kline", requestWindow, p)
		record(err)
		if err == nil {
			log(fmt.Sprintf("%s · получены торговые свечи", symbol))
		}
	}()
	wg.Add(1)
	go func() {
		defer wg.Done()
		var err error
		m.Marks, err = a.candles(ctx, symbol, "mark-price-kline", requestWindow, marks)
		record(err)
		if err == nil {
			log(fmt.Sprintf("%s · получены mark-свечи", symbol))
		}
	}()
	wg.Add(1)
	go func() {
		defer wg.Done()
		var err error
		m.Rates, err = a.getFunding(ctx, symbol, from-8*hourMS, b[4])
		record(err)
		if err == nil {
			log(fmt.Sprintf("%s · получен funding", symbol))
		}
	}()
	wg.Wait()
	if firstErr != nil {
		return nil, dataSummary{}, firstErr
	}
	hist, err := m.validate()
	if err != nil {
		// A fresh pagination can recover a transient short or incomplete funding page.
		log(fmt.Sprintf("%s · повторная сверка funding", symbol))
		rates, retryErr := a.getFunding(ctx, symbol, from-8*hourMS, b[4])
		if retryErr != nil {
			return nil, dataSummary{}, fmt.Errorf("%w, повтор: %v", err, retryErr)
		}
		m.Rates = rates
		hist, err = m.validate()
		if err != nil {
			return nil, dataSummary{}, err
		}
	}
	hash, err = writeCache(root, m)
	if err != nil {
		log(fmt.Sprintf("%s · кэш недоступен: %v", symbol, err))
	}
	return m, m.summary(hist, hash, false, time.Since(started)), nil
}

func (m *marketData) summary(hist map[string]int, hash string, cached bool, elapsed time.Duration) dataSummary {
	n := sort.Search(len(m.Rates), func(i int) bool { return m.Rates[i].T >= m.Window[4] }) -
		sort.Search(len(m.Rates), func(i int) bool { return m.Rates[i].T >= m.start() })
	return dataSummary{Source: m.Source, Bars: len(m.Prices), MarkBars: len(m.Marks), FundingEvents: n,
		FundingGaps: hist, Cache: cached, SHA256: hash, Seconds: elapsed.Seconds(), AvailableFrom: m.start(),
		FirstTrade: m.FirstTrade, Days: len(m.Prices) / barsPerDay, Partial: m.start() > m.Window[0]}
}
