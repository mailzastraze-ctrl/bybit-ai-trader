package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
	"testing"
)

// Prints the engine's signals on a CSV of 15m candles (T,O,H,L,C,V,Q) for the bot's cross-engine golden test
// (tests/test_atlas_family.py). Runs only with ATLAS_GOLDEN_CSV set.
func TestGoldenSignals(t *testing.T) {
	path := os.Getenv("ATLAS_GOLDEN_CSV")
	if path == "" {
		t.Skip("ATLAS_GOLDEN_CSV not set")
	}
	f, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	var c []candle
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		x := strings.Split(sc.Text(), ",")
		v := make([]float64, 7)
		for i := range x {
			v[i], _ = strconv.ParseFloat(x[i], 64)
		}
		c = append(c, candle{T: int64(v[0]), O: v[1], H: v[2], L: v[3], C: v[4], V: v[5], Q: v[6]})
	}
	for _, e := range []entry{{Family: 18, Period: 2, Level: 4, Side: -1, Filter: 68}, {Family: 5, Period: 3, Level: 8, Side: -1, Filter: 139}} {
		var out []string
		for _, s := range makeFrame(c, 45).signals(e) {
			out = append(out, strconv.FormatInt(c[s.at].T, 10))
		}
		fmt.Printf("GOLDEN %d %s\n", e.Family, strings.Join(out, ","))
	}
}
