package main

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

func cmdCheck(args []string) int {
	for _, arg := range args {
		switch arg {
		case "-h", "--help":
			fmt.Println("Uso: nui check [--verbose] [--no-color]")
			return 0
		case "--verbose", "verbose", "v", "--no-color":
		default:
			fmt.Fprintf(os.Stderr, "Opcion desconocida: %s\nUso: nui check [--verbose] [--no-color]\n", arg)
			return 2
		}
	}

	home, _ := os.UserHomeDir()
	repo := os.Getenv("REPO_DIR")
	if repo == "" {
		repo, _ = os.Getwd()
	}
	path := filepath.Join(home, ".local", "bin") + string(os.PathListSeparator) + os.Getenv("PATH")
	oldPath := os.Getenv("PATH")
	_ = os.Setenv("PATH", path)
	defer os.Setenv("PATH", oldPath)

	fmt.Println("Herramientas externas")
	for _, item := range []struct {
		name string
		cmd  string
		args []string
		hint string
	}{
		{"git", "git", []string{"--version"}, "instala git"},
		{"curl", "curl", []string{"--version"}, "instala curl"},
		{"python3", pythonCommandName(), []string{"--version"}, "instala Python 3"},
		{"rsync", "rsync", []string{"--version"}, "instala rsync"},
		{"nui", "", nil, "este binario"},
		{"dotnet", "dotnet", []string{"--version"}, "instala el SDK .NET 8"},
		{"node", "node", []string{"--version"}, "instala Node LTS"},
		{"npm", "npm", []string{"--version"}, "incluido con Node"},
	} {
		if item.name == "nui" {
			fmt.Printf("[OK] %s: %s\n", item.name, nuiVersion)
			continue
		}
		if item.cmd == "" {
			fmt.Printf("[WARN] %s: no instalado. %s\n", item.name, item.hint)
			continue
		}
		if out, err := commandVersion(item.cmd, item.args...); err == nil {
			fmt.Printf("[OK] %s: %s\n", item.name, strings.Split(strings.TrimSpace(out), "\n")[0])
		} else {
			fmt.Printf("[WARN] %s: no instalado. %s\n", item.name, item.hint)
		}
	}

	fmt.Println("\naec-unpacker")
	unpacker := filepath.Join(home, ".local", "share", "aec-unpacker", "unpack_aecdump")
	if _, err := os.Stat(unpacker); err == nil {
		fmt.Println("[OK] aec-unpacker: instalado en ~/.local/share/aec-unpacker")
	} else {
		fmt.Println("[WARN] aec-unpacker: no instalado; instala el asset local")
	}

	fmt.Println("\nEstructura del repo")
	if nestedDiagnose(repo) {
		fmt.Println("[ERROR] directorios anidados diagnose/diagnose")
	} else {
		fmt.Println("[OK] scripts de diagnostico sin anidar")
	}
	if trackedPycache(repo) {
		fmt.Println("[ERROR] __pycache__ versionado en git")
	} else {
		fmt.Println("[OK] sin __pycache__ versionado")
	}
	for _, name := range []string{"config/opencode/scripts/diagnose", "config/local-bin"} {
		if info, err := os.Stat(filepath.Join(repo, name)); err == nil && info.IsDir() {
			fmt.Printf("[OK] %s presente\n", name)
		} else {
			fmt.Printf("[ERROR] falta %s\n", name)
		}
	}
	return 0
}

func pythonCommandName() string {
	if _, err := exec.LookPath("python3"); err == nil {
		return "python3"
	}
	return "python"
}

func commandVersion(name string, args ...string) (string, error) {
	path, err := exec.LookPath(name)
	if err != nil {
		return "", err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, path, args...).CombinedOutput()
	if err != nil {
		return "", err
	}
	return string(out), nil
}

func nestedDiagnose(repo string) bool {
	root := filepath.Join(repo, "config", "opencode", "scripts")
	found := false
	_ = filepath.WalkDir(root, func(path string, d os.DirEntry, err error) error {
		if err != nil || !d.IsDir() {
			return nil
		}
		if filepath.Base(path) == "diagnose" {
			rel, _ := filepath.Rel(root, path)
			if strings.Contains(filepath.ToSlash(rel), "diagnose/diagnose") {
				found = true
				return filepath.SkipAll
			}
		}
		return nil
	})
	return found
}

func trackedPycache(repo string) bool {
	git, err := exec.LookPath("git")
	if err != nil {
		return false
	}
	out, err := exec.Command(git, "-C", repo, "ls-files").Output()
	if err != nil {
		return false
	}
	for _, path := range strings.Split(string(out), "\n") {
		if strings.Contains(path, "__pycache__") {
			return true
		}
	}
	return false
}
