package main

import (
	"os"
	"syscall"
	"unsafe"
)

func tryLock(f *os.File) error {
	var ov syscall.Overlapped
	lock := syscall.NewLazyDLL("kernel32.dll").NewProc("LockFileEx")
	ok, _, err := lock.Call(f.Fd(), 3, 0, 1, 0, uintptr(unsafe.Pointer(&ov)))
	if ok == 0 {
		return err
	}
	return nil
}
