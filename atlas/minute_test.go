//go:build minute

package main

import (
	"context"
	"testing"
	"time"
)

func TestMinuteEngine(t *testing.T) {
	full := synthetic(1440*400, 3)
	shift := (full.Prices[0].T/dayMS+1)*dayMS - full.Prices[0].T
	for i := range full.Prices {
		full.Prices[i].T += shift
		full.Marks[i].T += shift
	}
	full.Rates = nil
	for t0 := full.Prices[0].T - 8*hourMS; t0 <= full.Prices[len(full.Prices)-1].T+barMS; t0 += 8 * hourMS {
		full.Rates = append(full.Rates, funding{T: t0, Rate: 0.0001})
	}
	full.FundingMinutes, full.Version = 480, cacheV
	b := window(time.UnixMilli(full.Prices[0].T + 380*dayMS).UTC())
	m, err := sliceYear(full, b)
	if err != nil {
		t.Fatal(err)
	}
	started := time.Now()
	dev, err := develop(context.Background(), m, exitVariants*72, 2, func(int) {})
	if err != nil {
		t.Fatal(err)
	}
	found, err := examine(context.Background(), m, dev, slotsPerSymbol)
	if err != nil {
		t.Fatal(err)
	}
	fw := newForwardTape(full).run(config{Frame: 5, Entry: entry{Family: 0, Period: 2, Level: 2, Side: 1}, Stop: 4, Target: 4, Hold: 6}, b[4])
	if fw.M3 != nil {
		t.Fatal("synthetic history ends before 3 months forward")
	}
	if fw.Now == nil || fw.Now.Trades == 0 {
		t.Fatalf("no forward trades: %+v", fw.Now)
	}
	t.Logf("1m: tested %d in %.1fs, finalists %d, findings %d, forward %+v", dev.Tested, time.Since(started).Seconds(),
		len(dev.Finalists), len(found), *fw.Now)
}
