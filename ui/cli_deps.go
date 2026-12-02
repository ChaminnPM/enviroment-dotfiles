package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"
)

func findPython3() (string, error) {
	candidates := []string{"python3", "python"}
	if runtime.GOOS == "windows" {
		candidates = []string{"python", "python3"}
	}
	for _, name := range candidates {
		path, err := exec.LookPath(name)
		if err == nil && isPython3(path) {
			return path, nil
		}
	}
	if runtime.GOOS == "windows" {
		for _, pattern := range []string{
			filepath.Join(os.Getenv("LOCALAPPDATA"), "Programs", "Python", "Python*", "python.exe"),
			filepath.Join(os.Getenv("ProgramFiles"), "Python*", "python.exe"),
		} {
			matches, _ := filepath.Glob(pattern)
			for i := len(matches) - 1; i >= 0; i-- {
				if isPython3(matches[i]) {
					return matches[i], nil
				}
			}
		}
	}
	return "", fmt.Errorf("se requiere Python 3; instala Python 3 y vuelve a ejecutar")
}

func isPython3(path string) bool {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, path, "--version").CombinedOutput()
	return err == nil && strings.HasPrefix(string(out), "Python 3")
}

func installPython3() error {
	var argv []string
	switch runtime.GOOS {
	case "windows":
		winget, err := exec.LookPath("winget")
		if err != nil {
			return fmt.Errorf("se requiere Python 3; instala Python desde python.org o winget")
		}
		argv = []string{winget, "install", "--exact", "--silent", "--accept-source-agreements", "--accept-package-agreements", "--id", "Python.Python.3.13"}
	default:
		manager := ""
		for _, name := range []string{"apt-get", "dnf", "pacman", "zypper", "apk", "brew"} {
			if path, err := exec.LookPath(name); err == nil {
				manager = name
				argv = []string{path, "install", "python3"}
				if name == "apt-get" {
					argv = []string{path, "install", "-y", "python3"}
				}
				if name == "dnf" {
					argv = []string{path, "install", "-y", "python3"}
				}
				if name == "pacman" {
					argv = []string{path, "-S", "--noconfirm", "python"}
				}
				if name == "zypper" {
					argv = []string{path, "--non-interactive", "install", "python3"}
				}
				if name == "apk" {
					argv = []string{path, "add", "--no-cache", "python3"}
				}
				if name == "brew" {
					argv = []string{path, "install", "python@3.13"}
				}
				break
			}
		}
		if manager == "" {
			return fmt.Errorf("se requiere Python 3; no se encontró un gestor de paquetes conocido")
		}
		if os.Geteuid() != 0 && manager != "brew" {
			sudo, err := exec.LookPath("sudo")
			if err != nil {
				return fmt.Errorf("se requiere Python 3 y sudo no está disponible")
			}
			if exec.Command(sudo, "-v").Run() != nil {
				return fmt.Errorf("no se validaron credenciales sudo para instalar Python 3")
			}
			argv = append([]string{sudo, "-n"}, argv...)
		}
	}
	fmt.Println("Instalando Python 3 mediante el gestor del sistema")
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, argv[0], argv[1:]...)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("no se pudo instalar Python 3: %w", err)
	}
	return nil
}

func containsArg(args []string, want string) bool {
	for _, arg := range args {
		if arg == want {
			return true
		}
	}
	return false
}

func cmdDeps(args []string) int {
	repo := assetRepoPath()
	if repo == "" {
		fmt.Fprintln(os.Stderr, "nui deps: define REPO_DIR o ejecuta desde el repo privado")
		return 2
	}
	script := filepath.Join(repo, "scripts", "install-deps.py")
	if _, err := os.Stat(script); err != nil {
		fmt.Fprintln(os.Stderr, "nui deps: falta", script)
		return 2
	}
	python, err := findPython3()
	if err != nil {
		if envFlag("NUI_DRY_RUN") || containsArg(args, "--dry-run") {
			fmt.Println("##log [dry-run] instalar Python 3 con el gestor del sistema")
			return 0
		}
		if err := installPython3(); err != nil {
			fmt.Fprintln(os.Stderr, "nui deps:", err)
			return 1
		}
		python, err = findPython3()
		if err != nil {
			fmt.Fprintln(os.Stderr, "nui deps:", err)
			return 1
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, python, append([]string{script}, args...)...)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		var exit *exec.ExitError
		if errors.As(err, &exit) {
			return exit.ExitCode()
		}
		fmt.Fprintln(os.Stderr, "nui deps:", err)
		return 1
	}
	return 0
}
