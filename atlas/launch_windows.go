package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

func openWindow(url, cache string) error {
	for _, key := range []string{"ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"} {
		root := os.Getenv(key)
		if root == "" {
			continue
		}
		edge := filepath.Join(root, "Microsoft", "Edge", "Application", "msedge.exe")
		if _, err := os.Stat(edge); err != nil {
			continue
		}
		profile := filepath.Join(cache, "EdgeProfile")
		cmd := exec.Command(edge, "--app="+url, "--user-data-dir="+profile, "--no-first-run", "--disable-background-mode")
		if cmd.Start() == nil {
			go func() { _ = cmd.Wait() }()
			return nil
		}
	}
	proc := syscall.NewLazyDLL("shell32.dll").NewProc("ShellExecuteW")
	action, _ := syscall.UTF16PtrFromString("open")
	target, _ := syscall.UTF16PtrFromString(url)
	code, _, _ := proc.Call(0, uintptr(unsafe.Pointer(action)), uintptr(unsafe.Pointer(target)), 0, 0, 1)
	if code <= 32 {
		return fmt.Errorf("не удалось открыть браузер (код Windows %d)", code)
	}
	return nil
}

func showError(message string) {
	proc := syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
	title, _ := syscall.UTF16PtrFromString("Bybit Atlas")
	body, _ := syscall.UTF16PtrFromString(message)
	proc.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x10)
}
