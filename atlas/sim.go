package main

import (
	"math"
	"sort"
)

const taker = 0.00055

type assumptions struct{ fees, slip float64 }

var baseline = assumptions{fees: taker, slip: 1}
var stressed = assumptions{fees: 1.2 * taker, slip: 2}

type stats struct {
	trades, wins                int
	gains, losses               float64
	equity, peak, low, drawdown float64
}

func newStats() stats { return stats{equity: 1, peak: 1, low: 1} }

func (s *stats) record(ret float64) {
	ret = max(-1, ret)
	s.trades++
	if ret > 0 {
		s.gains += ret
		s.wins++
	} else {
		s.losses -= ret
	}
	s.equity *= 1 + ret
	s.mark(s.equity)
}

func (s *stats) mark(equity float64) {
	s.peak = max(s.peak, equity)
	s.low = min(s.low, equity)
	s.drawdown = max(s.drawdown, 1-equity/s.peak)
}

func (s stats) pf() float64 {
	if s.losses > 0 {
		return min(999, s.gains/s.losses)
	}
	if s.gains > 0 {
		return 999
	}
	return 0
}

func combined(items []stats) stats {
	out := newStats()
	for _, s := range items {
		out.trades += s.trades
		out.wins += s.wins
		out.gains += s.gains
		out.losses += s.losses
		out.drawdown = max(out.drawdown, s.drawdown, 1-out.equity*s.low/out.peak)
		out.peak = max(out.peak, out.equity*s.peak)
		out.low = min(out.low, out.equity*s.low)
		out.equity *= s.equity
	}
	return out
}

type tape struct {
	c                []candle
	fundPrefix, slip []float64
	tick             float64
	quarter          [5]int
	firstTrain       int
}

func newTape(m *marketData, quarters int) *tape {
	origin := m.start()
	n := int((m.Window[quarters] - origin) / barMS)
	out := &tape{c: m.Prices[:n:n], tick: m.Tick, firstTrain: m.firstTrainingQuarter(),
		fundPrefix: make([]float64, n+1), slip: make([]float64, n)}
	for i, b := range m.Window {
		out.quarter[i] = int(max(0, b-origin) / barMS)
	}
	for _, f := range m.Rates {
		if f.T >= origin && f.T < m.Window[quarters] {
			i := int((f.T - origin) / barMS)
			out.fundPrefix[i+1] = f.Rate * m.Marks[i].O
		}
	}
	for i := range n {
		out.fundPrefix[i+1] += out.fundPrefix[i]
		if i == 0 {
			out.slip[i] = 0.001
			continue
		}
		p := out.c[i-1]
		// Use only information available before the execution bar opens.
		volatility := (p.H - p.L) / p.C
		liquidity := 0.018 * math.Sqrt(100/max(100, p.Q))
		out.slip[i] = max(out.tick/p.C, min(0.006, 0.00012+0.045*volatility+liquidity))
	}
	return out
}

func (p *tape) levels(s signal, d float64, stop, target int) (float64, float64) {
	open := p.c[s.at].O
	dist := func(multiplier float64) float64 { return max(1, math.Round(multiplier*s.atr/p.tick)) * p.tick }
	return max(p.tick, open-d*dist(stops[stop])), max(p.tick, open+d*dist(targets[target]))
}

type tradeReturn struct {
	net, fees, slip, funding float64
}

func (p *tape) pnl(entry, exit int, raw, side float64, a assumptions) tradeReturn {
	o := p.c[entry].O
	entryFill := o * (1 + side*a.slip*p.slip[entry])
	exitFill := raw * (1 - side*a.slip*p.slip[exit])
	entryFill = max(p.tick, entryFill)
	exitFill = max(p.tick, exitFill)
	fee := a.fees * (1 + exitFill/entryFill)
	funding := -side * (p.fundPrefix[exit+1] - p.fundPrefix[entry+1]) / entryFill
	gross := side * (exitFill - entryFill) / entryFill
	return tradeReturn{
		net: gross - fee + funding, fees: fee,
		slip:    (math.Abs(entryFill-o) + math.Abs(exitFill-raw)) / entryFill,
		funding: funding,
	}
}

type rangeIndex struct {
	low, high []float64
	base      int
}

func makeIndex(c []candle) *rangeIndex {
	base := 1
	for base < len(c) {
		base *= 2
	}
	r := &rangeIndex{base: base, low: make([]float64, 2*base), high: make([]float64, 2*base)}
	for i := range base {
		r.low[base+i] = math.Inf(1)
		r.high[base+i] = math.Inf(-1)
	}
	for i, b := range c {
		r.low[base+i], r.high[base+i] = b.L, b.H
	}
	for i := base - 1; i > 0; i-- {
		r.low[i] = min(r.low[2*i], r.low[2*i+1])
		r.high[i] = max(r.high[2*i], r.high[2*i+1])
	}
	return r
}

func (r *rangeIndex) first(n, left, right, lo, hi int, price float64, upper bool) int {
	if right <= lo || hi <= left {
		return -1
	}
	if upper {
		if r.high[n] < price {
			return -1
		}
	} else if r.low[n] > price {
		return -1
	}
	if n >= r.base {
		return left
	}
	mid := (left + right) / 2
	at := r.first(n*2, left, mid, lo, hi, price, upper)
	if at >= 0 {
		return at
	}
	return r.first(n*2+1, mid, right, lo, hi, price, upper)
}

type fastHit struct {
	// Twice the bar index. Intrabar touches follow the opening print.
	at  int
	net float64
}
type preparedSignal struct {
	at     int
	stop   [len(stops)]fastHit
	target [len(targets)]fastHit
	time   [len(holds)]fastHit
}

func (p *tape) prepare(idx *rangeIndex, signals []signal, side, factor int) [3][]preparedSignal {
	return p.prepareInto(idx, signals, side, factor, [3][]preparedSignal{})
}

func (p *tape) prepareInto(idx *rangeIndex, signals []signal, side, factor int, out [3][]preparedSignal) [3][]preparedSignal {
	d := float64(side)
	for q := p.firstTrain; q < len(out); q++ {
		out[q] = out[q][:0]
		lo, hi := p.quarter[q], p.quarter[q+1]
		start := sort.Search(len(signals), func(i int) bool { return signals[i].at > lo })
		for _, s := range signals[start:] {
			if s.at >= hi {
				break
			}
			if p.c[s.at-1].V == 0 {
				continue
			}
			v := preparedSignal{at: s.at}
			cut := min(hi, s.at+factor*holds[len(holds)-1])
			for i := range stops {
				stop, _ := p.levels(s, d, i, 0)
				at := idx.first(1, 0, idx.base, s.at, cut, stop, side < 0)
				v.stop[i].at = 2 * hi
				if at >= 0 {
					raw := min(stop, p.c[at].O)
					if side < 0 {
						raw = max(stop, p.c[at].O)
					}
					when := 2*at + 1
					if d*(p.c[at].O-stop) <= 0 {
						when = 2 * at
					}
					v.stop[i] = fastHit{when, p.pnl(s.at, at, raw, d, baseline).net}
				}
			}
			for i := range targets {
				_, target := p.levels(s, d, 0, i)
				at := idx.first(1, 0, idx.base, s.at, cut, target, side > 0)
				v.target[i].at = 2 * hi
				if at >= 0 {
					when := 2*at + 1
					if d*(p.c[at].O-target) >= 0 {
						when = 2 * at
					}
					v.target[i] = fastHit{when, p.pnl(s.at, at, target, d, baseline).net}
				}
			}
			for i, hold := range holds {
				at := s.at + factor*hold
				if at >= hi {
					v.time[i] = fastHit{2 * hi, p.pnl(s.at, hi-1, p.c[hi-1].C, d, baseline).net}
				} else {
					v.time[i] = fastHit{2 * at, p.pnl(s.at, at, p.c[at].O, d, baseline).net}
				}
			}
			out[q] = append(out[q], v)
		}
	}
	return out
}

func fastReplay(signals []preparedSignal, c config) stats {
	s := newStats()
	exited := -1
	for i := range signals {
		e := &signals[i]
		if e.at <= exited {
			continue
		}
		fill := e.time[c.Hold]
		target := e.target[c.Target]
		stop := e.stop[c.Stop]
		if stop.at < fill.at && stop.at <= target.at {
			fill = stop
		} else if target.at < fill.at {
			fill = target
		}
		s.record(fill.net)
		exited = fill.at / 2
		if s.equity == 0 {
			break
		}
	}
	return s
}

type audit struct {
	stats                   stats
	daily                   []float64
	fees, slippage, funding float64
}

// The audit walks individual execution bars and does not use the search range index
// or its precomputed fills.
func (p *tape) replay(signals []signal, cfg config, quarter int, model assumptions, mark bool) audit {
	out := audit{stats: newStats()}
	lo, hi := p.quarter[quarter], p.quarter[quarter+1]
	if mark {
		out.daily = make([]float64, (hi-lo)/barsPerDay+1)
		out.daily[0] = 1
	}
	d := float64(cfg.Entry.Side)
	first := sort.Search(len(signals), func(i int) bool { return signals[i].at > lo })
	exited, markAt := lo-1, lo
	next := func(until int) {
		if !mark {
			return
		}
		for markAt < until {
			if (markAt-lo+1)%barsPerDay == 0 {
				out.daily[(markAt-lo+1)/barsPerDay] = out.stats.equity
			}
			markAt++
		}
	}
	for _, s := range signals[first:] {
		if s.at >= hi || out.stats.equity == 0 {
			break
		}
		if s.at <= exited || p.c[s.at-1].V == 0 {
			continue
		}
		next(s.at)
		stop, target := p.levels(s, d, cfg.Stop, cfg.Target)
		hold := s.at + holds[cfg.Hold]*cfg.Frame/baseMinutes
		var raw float64
		for i := s.at; i < hi; i++ {
			bar := p.c[i]
			switch {
			case i == hold:
				raw = bar.O
			case d*(bar.O-stop) <= 0:
				raw = bar.O
			case d*(bar.O-target) >= 0:
				raw = target
			case d > 0 && bar.L <= stop:
				raw = stop
			case d < 0 && bar.H >= stop:
				raw = stop
			case d > 0 && bar.H >= target, d < 0 && bar.L <= target:
				raw = target
			case i == hi-1:
				raw = bar.C
			default:
				if mark {
					equity := out.stats.equity * max(0, 1+p.pnl(s.at, i, bar.C, d, model).net)
					out.stats.mark(equity)
					if (i-lo+1)%barsPerDay == 0 {
						out.daily[(i-lo+1)/barsPerDay] = equity
					}
					markAt = i + 1
				}
				continue
			}
			exited = i
			ret := p.pnl(s.at, i, raw, d, model)
			out.fees += ret.fees * out.stats.equity
			out.slippage += ret.slip * out.stats.equity
			out.funding += ret.funding * out.stats.equity
			out.stats.record(ret.net)
			next(i + 1)
			break
		}
	}
	next(hi)
	return out
}
