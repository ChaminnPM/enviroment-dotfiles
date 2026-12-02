//go:build !windows

package main

import "os"

// openConsoleInput abre la terminal real cuando stdin viene de un pipe
// (caso `curl | bash`).
func openConsoleInput() (*os.File, error) {
	return os.OpenFile("/dev/tty", os.O_RDWR, 0)
}

// enableVirtualTerminal no aplica fuera de Windows.
func enableVirtualTerminal(f *os.File) {}
