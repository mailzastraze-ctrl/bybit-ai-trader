package main

import (
	"context"
	"testing"
	"time"
)

func TestTimeMachinePieces(t *testing.T) {
	full := synthetic(96*800, 3)
	// align to midnight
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
	d := time.UnixMilli(full.Prices[0].T + 500*dayMS).UTC()
	b := window(d)
	m, err := sliceYear(full, b)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := m.fundingQuality(); err != nil {
		t.Fatal(err)
	}
	dev, err := develop(context.Background(), m, 3*exitVariants*72, 2, func(int) {})
	if err != nil {
		t.Fatal(err)
	}
	found, err := examine(context.Background(), m, dev, slotsPerSymbol)
	if err != nil {
		t.Fatal(err)
	}
	ft := newForwardTape(full)
	cfg := config{Frame: 45, Entry: entry{Family: 18, Period: 2, Level: 4, Side: -1, Filter: 0}, Stop: 11, Target: 6, Hold: 4}
	fw := ft.run(cfg, b[4])
	if fw.M3 == nil || fw.Now == nil {
		t.Fatalf("forward windows missing %+v", fw)
	}
	t.Logf("tested %d finalists %d findings %d forward3m %+v", dev.Tested, len(dev.Finalists), len(found), *fw.M3)
}
