package main

import (
	"compress/gzip"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestUpdateNuiDryRunVerifiesPackagedArtifactWithoutWriting(t *testing.T) {
	root := t.TempDir()
	binDir := filepath.Join(root, "bin")
	home := filepath.Join(root, "home")
	if err := os.MkdirAll(binDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(home, 0o755); err != nil {
		t.Fatal(err)
	}
	artifact := "nui-" + runtime.GOOS + "-" + runtime.GOARCH + ".gz"
	if runtime.GOOS == "windows" {
		artifact = "nui-windows-" + runtime.GOARCH + ".exe.gz"
	}
	f, err := os.Create(filepath.Join(binDir, artifact))
	if err != nil {
		t.Fatal(err)
	}
	zw := gzip.NewWriter(f)
	_, _ = zw.Write([]byte("fake executable"))
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(binDir, "VERSION"), []byte("9.8.7\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := updateSums(binDir); err != nil {
		t.Fatal(err)
	}
	oldRepo, oldHome, oldProfile := os.Getenv("REPO_DIR"), os.Getenv("HOME"), os.Getenv("USERPROFILE")
	_ = os.Setenv("REPO_DIR", root)
	_ = os.Setenv("HOME", home)
	_ = os.Setenv("USERPROFILE", home)
	defer func() {
		_ = os.Setenv("REPO_DIR", oldRepo)
		_ = os.Setenv("HOME", oldHome)
		_ = os.Setenv("USERPROFILE", oldProfile)
	}()
	if err := updateNui(updateOptions{yes: true, dryRun: true}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(home, ".local", "bin")); !os.IsNotExist(err) {
		t.Fatalf("dry-run creó el directorio de instalación: %v", err)
	}
}
