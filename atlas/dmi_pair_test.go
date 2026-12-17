package main

import (
	"math"
	"testing"
)

func (f *frameData) referenceStage2DMI(n int, adx bool) []float64 {
	size := len(f.close)
	up, dn, ranges := emptySeries(size), emptySeries(size), make([]float64, size)
	for i := range size {
		ranges[i] = f.high[i] - f.low[i]
		if i == 0 {
			continue
		}
		a, b := f.high[i]-f.high[i-1], f.low[i-1]-f.low[i]
		up[i], dn[i] = 0, 0
		if a > 0 && a > b {
			up[i] = a
		}
		if b > 0 && b > a {
			dn[i] = b
		}
		ranges[i] = max(ranges[i], math.Abs(f.high[i]-f.close[i-1]), math.Abs(f.low[i]-f.close[i-1]))
	}
	a, b, tr := rma(up, n), rma(dn, n), rma(ranges, n)
	for i := range a {
		if adx {
			sum := a[i] + b[i]
			if sum == 0 {
				a[i] = 0
			} else {
				a[i] = 100 * math.Abs(a[i]-b[i]) / sum
			}
		} else {
			if tr[i] == 0 {
				a[i] = 0
			} else {
				a[i] = 100 * (a[i] - b[i]) / tr[i]
			}
		}
	}
	if adx {
		return rma(a, n)
	}
	return a
}

func TestStage2DMIPairExact(t *testing.T) {
	for _, size := range []int{0, 1, 1000} {
		f := &frameData{close: make([]float64, size), high: make([]float64, size), low: make([]float64, size)}
		for i := range size {
			f.close[i] = 100 + 2*math.Sin(float64(i)/9) + float64(i)/100
			f.high[i], f.low[i] = f.close[i]+1, f.close[i]-1
			if i%113 == 0 {
				f.close[i], f.high[i], f.low[i] = math.NaN(), math.NaN(), math.NaN()
			}
		}
		for _, n := range []int{4, 6, 8, 10, 12, 15, 18, 22, 27, 34, 42, 52, 65, 80, 96, 120} {
			p := f.dmiPair(n)
			for k, adx := range []bool{false, true} {
				want := f.referenceStage2DMI(n, adx)
				for i, v := range want {
					got := p[k*size+i]
					if math.Float64bits(got) != math.Float64bits(v) && !(math.IsNaN(got) && math.IsNaN(v)) {
						t.Fatalf("n=%d adx=%v i=%d: %v != %v", n, adx, i, got, v)
					}
				}
			}
		}
	}
}
