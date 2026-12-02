//go:build !windows

package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestPathAddPersistsAndUpdatesCurrentInstallProcess(t *testing.T) {
	home := t.TempDir()
	oldHome, oldPath := os.Getenv("HOME"), os.Getenv("PATH")
	if err := os.Setenv("HOME", home); err != nil {
		t.Fatal(err)
	}
	if err := os.Setenv("PATH", "/tmp/current-path"); err != nil {
		t.Fatal(err)
	}
	defer func() {
		_ = os.Setenv("HOME", oldHome)
		_ = os.Setenv("PATH", oldPath)
	}()

	dir := filepath.Join(home, ".local", "bin")
	if err := pathAddStep(dir, func(string) {}); err != nil {
		t.Fatal(err)
	}
	if got := os.Getenv("PATH"); got != dir+string(os.PathListSeparator)+"/tmp/current-path" {
		t.Fatalf("PATH actual = %q", got)
	}
	if err := pathAddStep(dir, func(string) {}); err != nil {
		t.Fatal(err)
	}
	if got := strings.Count(os.Getenv("PATH"), dir); got != 1 {
		t.Fatalf("PATH duplicó la ruta: %q", os.Getenv("PATH"))
	}
	data, err := os.ReadFile(filepath.Join(home, ".profile"))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(data), pathHeader) || !strings.Contains(string(data), pathFooter) {
		t.Fatalf("bloque gestionado ausente: %s", data)
	}
}
