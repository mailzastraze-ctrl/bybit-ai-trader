//go:build !windows

package main

import (
	"os/exec"
	"runtime"
)

func openWindow(url, _ string) error {
	command := "xdg-open"
	if runtime.GOOS == "darwin" {
		command = "open"
	}
	cmd := exec.Command(command, url)
	if err := cmd.Start(); err != nil {
		return err
	}
	go func() { _ = cmd.Wait() }()
	return nil
}

func showError(string) {}
