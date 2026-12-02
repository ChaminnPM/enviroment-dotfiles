package main

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"
)

type updateOptions struct {
	what   string
	yes    bool
	dryRun bool
}

func cmdUpdate(args []string) int {
	opts := updateOptions{what: "all", dryRun: envFlag("NUI_DRY_RUN")}
	for _, arg := range args {
		switch arg {
		case "all", "nui", "dotnet":
			opts.what = arg
		case "--yes", "-y":
			opts.yes = true
		case "--dry-run":
			opts.dryRun = true
		case "--verbose", "verbose", "v", "--no-color":
		case "-h", "--help":
			fmt.Println("Uso: nui update [all|nui|dotnet] [--yes] [--dry-run]")
			return 0
		default:
			fmt.Fprintf(os.Stderr, "Opcion desconocida: %s\n", arg)
			return 2
		}
	}

	rc := 0
	if opts.what == "all" || opts.what == "nui" {
		if err := updateNui(opts); err != nil {
			fmt.Fprintln(os.Stderr, "nui update:", err)
			rc = 1
		}
	}
	if opts.what == "all" || opts.what == "dotnet" {
		if err := updateDotnet(opts); err != nil {
			fmt.Fprintln(os.Stderr, "nui update:", err)
			rc = 1
		}
	}
	if rc == 0 {
		fmt.Println("Proceso terminado")
	}
	return rc
}

const publicBinURL = "https://raw.githubusercontent.com/ChaminnPM/enviroment-dotfiles/main/bin/"

func nuBinBase() string {
	if value := os.Getenv("NUI_PUBLIC_BIN_URL"); value != "" {
		return strings.TrimRight(value, "/") + "/"
	}
	return publicBinURL
}

func publicGet(name string) ([]byte, error) {
	client := &http.Client{Timeout: 120 * time.Second}
	resp, err := client.Get(nuBinBase() + name)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("%s: HTTP %d", name, resp.StatusCode)
	}
	return io.ReadAll(resp.Body)
}

func publicGetFile(name, dst string) error {
	client := &http.Client{Timeout: 10 * time.Minute}
	resp, err := client.Get(nuBinBase() + name)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("%s: HTTP %d", name, resp.StatusCode)
	}
	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	defer out.Close()
	_, err = io.Copy(out, resp.Body)
	return err
}

// nuiArtifact devuelve version y ruta del .gz a instalar: usa bin/ del checkout
// si esta (desarrollo local) o descarga el artefacto publicado del repo publico.
func nuiArtifact(artifact string) (string, string, func(), error) {
	if repo := assetRepoPath(); repo != "" {
		bindir := filepath.Join(repo, "bin")
		if data, err := os.ReadFile(filepath.Join(bindir, "VERSION")); err == nil {
			version := strings.TrimSpace(string(data))
			local := filepath.Join(bindir, artifact)
			if version != "" {
				if _, err := os.Stat(local); err == nil {
					return version, local, func() {}, nil
				}
			}
		}
	}
	dir, err := os.MkdirTemp("", "nui-update-")
	if err != nil {
		return "", "", func() {}, err
	}
	cleanup := func() { _ = os.RemoveAll(dir) }
	data, err := publicGet("VERSION")
	if err != nil {
		cleanup()
		return "", "", func() {}, fmt.Errorf("no se pudo leer bin/VERSION publicado: %w", err)
	}
	version := strings.TrimSpace(string(data))
	if version == "" {
		cleanup()
		return "", "", func() {}, fmt.Errorf("bin/VERSION publicado esta vacio")
	}
	compressed := filepath.Join(dir, artifact)
	if err := publicGetFile(artifact, compressed); err != nil {
		cleanup()
		return "", "", func() {}, fmt.Errorf("no se pudo descargar %s: %w", artifact, err)
	}
	sums, err := publicGet("SHA256SUMS")
	if err != nil {
		cleanup()
		return "", "", func() {}, fmt.Errorf("no se pudo leer SHA256SUMS: %w", err)
	}
	if err := os.WriteFile(filepath.Join(dir, "SHA256SUMS"), sums, 0o644); err != nil {
		cleanup()
		return "", "", func() {}, err
	}
	return version, compressed, cleanup, nil
}

func updateNui(opts updateOptions) error {
	arch := runtime.GOARCH
	artifact := "nui-" + runtime.GOOS + "-" + arch + ".gz"
	if runtime.GOOS == "windows" {
		artifact = "nui-windows-" + arch + ".exe.gz"
	}
	version, compressed, cleanup, err := nuiArtifact(artifact)
	if err != nil {
		return err
	}
	defer cleanup()
	if err := verifyBinaryChecksum(compressed); err != nil {
		return fmt.Errorf("checksum %s: %w", artifact, err)
	}

	home, _ := os.UserHomeDir()
	binaryName := "nui"
	if runtime.GOOS == "windows" {
		binaryName += ".exe"
	}
	dest := filepath.Join(home, ".local", "bin", binaryName)
	if have, err := commandVersion(dest, "version"); err == nil && strings.Contains(have, version) {
		fmt.Printf("nui ya está en %s\n", version)
		return nil
	}
	if !confirmUpdate(opts, "Actualizar nui a "+version+"?") {
		return nil
	}
	if opts.dryRun {
		fmt.Printf("[dry-run] instalar %s y reemplazar %s\n", compressed, dest)
		return nil
	}
	if err := installGzipBinary(compressed, dest); err != nil {
		return fmt.Errorf("no se pudo instalar nui en %s: %w", dest, err)
	}
	fmt.Printf("nui actualizado a %s en %s\n", version, dest)
	return nil
}

func assetRepoPath() string {
	if repo := os.Getenv("REPO_DIR"); repo != "" {
		if info, err := os.Stat(repo); err == nil && info.IsDir() {
			return repo
		}
	}
	return syncRepoPath()
}

func updateDotnet(opts updateOptions) error {
	channel := os.Getenv("DOTNET_CHANNEL")
	if channel == "" {
		channel = "8.0"
	}
	if have, err := commandVersion("dotnet", "--version"); err == nil {
		version := strings.TrimSpace(have)
		if version == channel || strings.HasPrefix(version, channel+".") {
			fmt.Printf("dotnet ya está en %s\n", version)
			return nil
		}
		fmt.Printf("dotnet instalado: %s\n", version)
	}
	if !confirmUpdate(opts, "Instalar/actualizar .NET SDK "+channel+"?") {
		return nil
	}
	if opts.dryRun {
		fmt.Printf("[dry-run] instalar .NET SDK %s\n", channel)
		return nil
	}
	repo := assetRepoPath()
	if repo == "" {
		return fmt.Errorf("no se encontró scripts/install-deps.py; ejecuta nui update desde el repo privado")
	}
	script := filepath.Join(repo, "scripts", "install-deps.py")
	if _, err := os.Stat(script); err != nil {
		return fmt.Errorf("falta %s", script)
	}
	python, err := exec.LookPath(pythonCommandName())
	if err != nil {
		return fmt.Errorf("se requiere Python 3")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, python, script, "--dotnet", "--channel", channel)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("falló la instalación de .NET SDK %s: %w", channel, err)
	}
	return nil
}

func confirmUpdate(opts updateOptions, question string) bool {
	if opts.yes || envFlag("NUI_NONINTERACTIVE") {
		return true
	}
	if !isTTY(os.Stdin) || !isTTY(os.Stdout) {
		return false
	}
	self, err := os.Executable()
	if err != nil {
		return false
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, self, "confirm", question)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	return cmd.Run() == nil
}
