package main

// Resolucion del remoto privado sin hardcodear su nombre en el codigo publico:
// se usa NUI_REPO_URL o el origin del checkout actual.

import (
	"os"
	"os/exec"
	"strings"
)

func privateRepoURL() string {
	if value := strings.TrimSpace(os.Getenv("NUI_REPO_URL")); value != "" {
		return value
	}
	repo := syncRepoPath()
	if repo == "" {
		if wd, err := os.Getwd(); err == nil {
			repo = wd
		}
	}
	if repo == "" {
		return ""
	}
	out, err := exec.Command("git", "-C", repo, "remote", "get-url", "origin").Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(out))
}
