package main

// Lectura de opciones dinamicas para formularios del plan (options_from).
// Vive aparte de cualquier subcomando: el runner schema 2 solo necesita
// parsear listas, no clonar repositorios.

import (
	"fmt"
	"os"
	"regexp"
	"strings"
)

var safeRepoPart = regexp.MustCompile(`^[A-Za-z0-9._-]+$`)

type repoChoice struct {
	group string
	name  string
}

func readRepoChoices(path string) ([]repoChoice, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("No existe %s", path)
	}
	group := "Common"
	var choices []repoChoice
	for _, line := range strings.Split(string(data), "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		if strings.HasPrefix(line, "#") {
			g := strings.TrimSpace(strings.TrimPrefix(line, "#"))
			if i := strings.Index(g, "->"); i >= 0 {
				g = strings.TrimSpace(g[:i])
			}
			if fields := strings.Fields(g); len(fields) > 0 {
				group = fields[0]
			}
			continue
		}
		if !safeRepoPart.MatchString(line) || line == "." || line == ".." || strings.Contains(line, "..") {
			return nil, fmt.Errorf("Nombre de repositorio invalido en config/repos.txt: %q", line)
		}
		choices = append(choices, repoChoice{group: group, name: line})
	}
	return choices, nil
}
