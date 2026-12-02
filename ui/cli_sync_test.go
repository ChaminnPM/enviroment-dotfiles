package main

import (
	"compress/gzip"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestSyncPathBacksUpAndPreservesUnrelatedFiles(t *testing.T) {
	root := t.TempDir()
	src, dst := filepath.Join(root, "src"), filepath.Join(root, "dst")
	if err := os.MkdirAll(src, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(dst, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(src, "managed.txt"), []byte("new"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dst, "managed.txt"), []byte("old"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dst, "user.txt"), []byte("keep"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := syncPath(src, dst, syncOptions{}); err != nil {
		t.Fatal(err)
	}
	if got, _ := os.ReadFile(filepath.Join(dst, "managed.txt")); string(got) != "new" {
		t.Fatalf("asset actualizado = %q", got)
	}
	if got, _ := os.ReadFile(filepath.Join(dst, "user.txt")); string(got) != "keep" {
		t.Fatalf("archivo ajeno eliminado: %q", got)
	}
	backups, err := filepath.Glob(dst + ".*")
	if err != nil || len(backups) != 1 {
		t.Fatalf("backup esperado, encontrados %v (%v)", backups, err)
	}
}

func TestSeedKnownHostsMergesAndBacksUp(t *testing.T) {
	root, home := t.TempDir(), t.TempDir()
	src := filepath.Join(root, "config", "ssh", "known_hosts")
	dst := filepath.Join(home, ".ssh", "known_hosts")
	if err := os.MkdirAll(filepath.Dir(src), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(src, []byte("# pinned\ngithub.com ssh-ed25519 key\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(dst, []byte("custom.example ssh-ed25519 custom\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := seedKnownHosts(root, home, syncOptions{}); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(dst)
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	for _, line := range []string{"custom.example ssh-ed25519 custom", "# pinned", "github.com ssh-ed25519 key"} {
		if !strings.Contains(text, line) {
			t.Errorf("línea no preservada/agregada: %q en %q", line, text)
		}
	}
	if strings.Count(text, "github.com ssh-ed25519 key") != 1 {
		t.Fatalf("known_hosts duplicó la clave fijada: %q", text)
	}
	backups, err := filepath.Glob(dst + ".*")
	if err != nil || len(backups) != 1 {
		t.Fatalf("backup de known_hosts esperado, encontrados %v (%v)", backups, err)
	}
}

func TestSyncLockExcludesConcurrentRuns(t *testing.T) {
	logDir := t.TempDir()
	lock, err := acquireSyncLock(logDir)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := acquireSyncLock(logDir); err == nil {
		t.Fatal("se aceptó una segunda ejecución concurrente")
	}
	releaseSyncLock(lock)
	second, err := acquireSyncLock(logDir)
	if err != nil {
		t.Fatalf("lock no liberado: %v", err)
	}
	releaseSyncLock(second)
}

func TestVerifyBinaryChecksum(t *testing.T) {
	dir := t.TempDir()
	bin := filepath.Join(dir, "tool.gz")
	if err := os.WriteFile(bin, []byte("compressed bytes"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := updateSums(dir); err != nil {
		t.Fatal(err)
	}
	if err := verifyBinaryChecksum(bin); err != nil {
		t.Fatalf("checksum válido rechazado: %v", err)
	}
	if err := os.WriteFile(bin, []byte("tampered"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := verifyBinaryChecksum(bin); err == nil {
		t.Fatal("aceptó un binario alterado")
	}
}

func TestSyncLocalBinariesInstallsOnlyCurrentPlatform(t *testing.T) {
	root := t.TempDir()
	repo, home := filepath.Join(root, "repo"), filepath.Join(root, "home")
	binDir := filepath.Join(repo, "config", "local-bin")
	if err := os.MkdirAll(binDir, 0o755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"tool.gz", "tool.exe.gz"} {
		f, err := os.Create(filepath.Join(binDir, name))
		if err != nil {
			t.Fatal(err)
		}
		zw := gzip.NewWriter(f)
		if _, err := zw.Write([]byte(name)); err != nil {
			t.Fatal(err)
		}
		if err := zw.Close(); err != nil {
			t.Fatal(err)
		}
		if err := f.Close(); err != nil {
			t.Fatal(err)
		}
	}
	if err := updateSums(binDir); err != nil {
		t.Fatal(err)
	}
	if err := syncLocalBinaries(repo, home, syncOptions{}); err != nil {
		t.Fatal(err)
	}
	linuxPath := filepath.Join(home, ".local", "bin", "tool")
	windowsPath := filepath.Join(home, ".local", "bin", "tool.exe")
	_, linuxErr := os.Stat(linuxPath)
	_, windowsErr := os.Stat(windowsPath)
	if runtime.GOOS == "windows" {
		if !os.IsNotExist(linuxErr) || windowsErr != nil {
			t.Fatalf("filtrado Windows incorrecto: linux=%v windows=%v", linuxErr, windowsErr)
		}
	} else if linuxErr != nil || !os.IsNotExist(windowsErr) {
		t.Fatalf("filtrado Unix incorrecto: linux=%v windows=%v", linuxErr, windowsErr)
	}
}

func TestTailTextLines(t *testing.T) {
	if got := tailTextLines("a\nb\nc\n", 2); got != "b\nc" {
		t.Fatalf("tailTextLines = %q", got)
	}
	if got := tailTextLines("", 2); strings.TrimSpace(got) != "" {
		t.Fatalf("tail vacío = %q", got)
	}
}

func TestSyncRepoPathDoesNotFindOutsideCheckout(t *testing.T) {
	oldRepo := os.Getenv("REPO_DIR")
	oldCwd, _ := os.Getwd()
	tmp := t.TempDir()
	if err := os.Chdir(tmp); err != nil {
		t.Fatal(err)
	}
	_ = os.Unsetenv("REPO_DIR")
	defer func() {
		_ = os.Chdir(oldCwd)
		_ = os.Setenv("REPO_DIR", oldRepo)
	}()
	if got := syncRepoPath(); got != "" {
		t.Fatalf("syncRepoPath encontró repo inesperado: %s", got)
	}
}
