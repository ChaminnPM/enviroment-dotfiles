package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestNestedDiagnose(t *testing.T) {
	repo := t.TempDir()
	root := filepath.Join(repo, "config", "opencode", "scripts")
	if err := os.MkdirAll(filepath.Join(root, "diagnose", "diagnose"), 0o755); err != nil {
		t.Fatal(err)
	}
	if !nestedDiagnose(repo) {
		t.Fatal("detecta el anidamiento diagnose/diagnose")
	}
	if err := os.RemoveAll(filepath.Join(root, "diagnose", "diagnose")); err != nil {
		t.Fatal(err)
	}
	if nestedDiagnose(repo) {
		t.Fatal("no debe reportar un único directorio diagnose")
	}
}

func TestTrackedPycache(t *testing.T) {
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git no instalado")
	}
	repo := t.TempDir()
	for _, args := range [][]string{{"init", "-q", repo}, {"-C", repo, "config", "user.email", "test@example.invalid"}, {"-C", repo, "config", "user.name", "Test"}} {
		if out, err := exec.Command("git", args...).CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v: %s", args, err, out)
		}
	}
	pycache := filepath.Join(repo, "pkg", "__pycache__", "x.pyc")
	if err := os.MkdirAll(filepath.Dir(pycache), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(pycache, []byte("x"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := exec.Command("git", "-C", repo, "add", "--", "pkg/__pycache__/x.pyc").Run(); err != nil {
		t.Fatal(err)
	}
	if !trackedPycache(repo) {
		t.Fatal("detecta __pycache__ registrado en git")
	}
}
