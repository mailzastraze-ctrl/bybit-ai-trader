package main

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestCalendarAndTickerParsing(t *testing.T) {
	b := window(time.Date(2024, 5, 31, 22, 15, 0, 0, time.UTC))
	want := []string{"2023-05-31", "2023-08-31", "2023-11-30", "2024-02-29", "2024-05-31"}
	for i, v := range want {
		if dateMS(b[i]) != v || b[i]%dayMS != 0 {
			t.Fatalf("boundary %d: %s want %s", i, timeMS(b[i]), v)
		}
	}
	got, err := parseSymbols("btc, BYBIT:BTCUSDT.P /\n")
	if err == nil {
		t.Fatalf("accepted malformed input %v", got)
	}
	got, err = parseSymbols("btc, BYBIT:BTCUSDT.P ray pepe SUI/USDT")
	if err != nil || !slices.Equal(got, []string{"BTCUSDT", "RAYDIUMUSDT", "1000PEPEUSDT", "SUIUSDT"}) {
		t.Fatalf("parse = %v %v", got, err)
	}
}

func TestCandlePagesRecoverGapAndRejectConflict(t *testing.T) {
	b := window(time.Date(2026, 12, 13, 0, 0, 0, 0, time.UTC))
	b[4] = b[0] + 10*barMS
	for _, mode := range []string{"gap", "conflict", "permanent"} {
		t.Run(mode, func(t *testing.T) {
			var calls atomic.Int32
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				attempt := calls.Add(1)
				from, _ := strconv.ParseInt(r.URL.Query().Get("start"), 10, 64)
				to, _ := strconv.ParseInt(r.URL.Query().Get("end"), 10, 64)
				var rows [][]string
				if attempt == 1 {
					w.WriteHeader(503)
					return
				}
				for ts := to + 1 - barMS; ts >= from; ts -= barMS {
					if ts == b[0]+3*barMS && (attempt == 2 && mode == "gap" || mode == "permanent") {
						continue
					}
					base := []string{strconv.FormatInt(ts, 10), "100", "101", "99", "100", "12", "1200"}
					rows = append(rows, base)
				}
				if mode == "conflict" {
					duplicate := slices.Clone(rows[0])
					duplicate[2] = "102"
					rows = append(rows, duplicate)
				}
				_ = json.NewEncoder(w).Encode(map[string]any{"retCode": 0, "result": map[string]any{
					"symbol": "BTCUSDT", "category": "linear", "list": rows,
				}})
			}))
			defer server.Close()
			api := &bybit{client: server.Client(), base: server.URL}
			got, err := api.candles(context.Background(), "BTCUSDT", "kline", b, nil)
			switch mode {
			case "gap":
				if err != nil || len(got) != 10 || got[3].T != b[0]+3*barMS || calls.Load() != 3 {
					t.Fatalf("recovery failed %v %d %d", err, len(got), calls.Load())
				}
			case "conflict":
				if err == nil || !strings.Contains(err.Error(), "дубликаты") {
					t.Fatalf("conflict accepted: %v", err)
				}
			case "permanent":
				if err == nil || !strings.Contains(err.Error(), "отсутствуют 1 свечей") {
					t.Fatalf("gap accepted: %v", err)
				}
			}
		})
	}
}

func TestFundingCompleteness(t *testing.T) {
	m := &marketData{Window: window(time.Date(2026, 12, 13, 0, 0, 0, 0, time.UTC)), FundingMinutes: 480}
	for at := m.Window[0] - 8*hourMS; at <= m.Window[4]; at += 8 * hourMS {
		m.Rates = append(m.Rates, funding{T: at, Rate: 0.0001})
	}
	hist, err := m.fundingQuality()
	if err != nil || hist["8ч"] != 1096 {
		t.Fatalf("usual series: %v %v", hist, err)
	}
	m.Rates = append(m.Rates[:41], m.Rates[42:]...)
	if _, err = m.fundingQuality(); err == nil {
		t.Fatal("missed funding was accepted")
	}
}

func TestAvailableHistoryUsesActualFirstCandle(t *testing.T) {
	b := window(time.Date(2026, 12, 13, 0, 0, 0, 0, time.UTC))
	midnight := time.Date(2026, 3, 9, 0, 0, 0, 0, time.UTC).UnixMilli()
	first := midnight + 11*barMS
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start, _ := strconv.ParseInt(r.URL.Query().Get("start"), 10, 64)
		var rows [][]string
		if start == midnight {
			at := first
			if strings.Contains(r.URL.Path, "mark-price") {
				at -= barMS
			}
			for _, ts := range []int64{at + barMS, at} {
				rows = append(rows, []string{strconv.FormatInt(ts, 10), "100", "101", "99", "100", "12", "1200"})
			}
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"retCode": 0, "result": map[string]any{
			"symbol": "XAUUSDT", "category": "linear", "list": rows,
		}})
	}))
	defer server.Close()
	api := &bybit{client: server.Client(), base: server.URL}
	from, trade, err := api.availableHistory(context.Background(), "XAUUSDT", b, midnight+2*hourMS)
	if err != nil || from != midnight+dayMS || trade != first {
		t.Fatalf("available history: start %s trade %s err %v", timeMS(from), timeMS(trade), err)
	}
}

func TestRealBybitCrossCheck(t *testing.T) {
	root := os.Getenv("ATLAS_REAL_CACHE")
	if root == "" {
		t.Skip("set ATLAS_REAL_CACHE to use real Bybit snapshots")
	}
	for _, s := range []string{"XAUUSDT", "BTCUSDT", "ETHUSDT", "SOLUSDT", "MNTUSDT"} {
		t.Run(s, func(t *testing.T) {
			t.Parallel()
			m, hash := readCache(root, s)
			if m == nil {
				t.Fatalf("no market snapshot for %s", s)
			}
			ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
			defer cancel()
			api := newBybit()
			api.base = m.Source
			for q := 0; q < 4; q++ {
				first := max(m.start(), m.Window[q])
				if first >= m.Window[q+1] {
					continue
				}
				at := first + min(int64(11+3*q), (m.Window[q+1]-first)/(2*dayMS))*dayMS + 6*hourMS
				query := symbolQuery(s)
				query.Set("interval", "60")
				query.Set("start", strconv.FormatInt(at, 10))
				query.Set("end", strconv.FormatInt(at+hourMS-1, 10))
				query.Set("limit", "1")
				result, err := api.request(ctx, "kline", query)
				if err != nil {
					t.Fatal(err)
				}
				var decoded struct{ List [][]string }
				if err := json.Unmarshal(result.Result, &decoded); err != nil || len(decoded.List) != 1 {
					t.Fatalf("bad native kline response: %v", err)
				}
				native, err := parseCandle(decoded.List[0], false)
				if err != nil || native.T != at {
					t.Fatalf("bad native candle: %v %v", native, err)
				}
				offset := (at - m.start()) / barMS
				chunk := m.Prices[offset : offset+4]
				h, l, qv, v := chunk[0].H, chunk[0].L, 0.0, 0.0
				for _, c := range chunk {
					h, l, qv, v = max(h, c.H), min(l, c.L), qv+c.Q, v+c.V
				}
				closeEnough := func(a, b float64) bool { return math.Abs(a-b) <= max(1e-9, math.Abs(a)*0.00001) }
				if chunk[0].O != native.O || chunk[3].C != native.C || h != native.H || l != native.L ||
					!closeEnough(v, native.V) || !closeEnough(qv, native.Q) {
					t.Fatalf("%s mismatch between native H1 and 4×M15 at %s: native %+v / local O=%g H=%g L=%g C=%g V=%g Q=%g", s, timeMS(at), native, chunk[0].O, h, l, chunk[3].C, v, qv)
				}
			}
			for _, at := range []int64{m.start() + 8*hourMS, m.Window[3] + 16*hourMS, m.Window[4] - 8*hourMS} {
				probe, err := api.getFunding(ctx, s, at-1, at)
				if err != nil || len(probe) != 1 || probe[0].T != at || !slices.Contains(m.Rates, probe[0]) {
					t.Fatalf("%s funding crosscheck %s: %v %v", s, timeMS(at), probe, err)
				}
				bar, err := api.candlePage(ctx, s, "mark-price-kline", at, at+barMS)
				if err != nil || len(bar) != 1 || bar[0] != m.Marks[(at-m.start())/barMS] {
					t.Fatalf("%s mark crosscheck %s: %v %v", s, timeMS(at), bar, err)
				}
			}
			t.Log(fmt.Sprintf("%s: 4 native H1, 3 funding and 3 mark checks matched; archive %s", s, hash))
		})
	}
}
