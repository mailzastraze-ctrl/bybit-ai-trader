//go:build !minute

package main

// The owner's Atlas: 15-minute Bybit candles grouped into the frames below.
const baseMinutes = 15

var frames = []int{15, 30, 45, 60, 90, 120, 180, 240, 360}
