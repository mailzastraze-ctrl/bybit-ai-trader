//go:build minute

package main

// 1-minute pilot (owner, 13.12.2026: «смотрел и разбирал с самых малых таймфреймов, чуть ли не с 1м … закономерности которые
// постоянно повторяются»): the same engine on Bybit's 1-minute candles, frames from 1 to 30 minutes. Build with -tags minute.
const baseMinutes = 1

var frames = []int{1, 2, 3, 5, 10, 15, 30}
