//go:build !windows

package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// Marcas del bloque gestionado en ~/.profile (idempotente: la segunda
// ejecución del paso no lo duplica).
const (
	pathHeader = "# >>> nui path-add >>>"
	pathFooter = "# <<< nui path-add <<<"
)

// pathAddStep añade dir al PATH persistente del usuario. En Unix eso es un
// bloque POSIX gestionado en ~/.profile: se crea o actualiza sin tocar el resto del
// archivo y conservando sus permisos.
func pathAddStep(dir string, emit func(string)) error {
	if strings.TrimSpace(dir) == "" {
		return errors.New("dir vacío")
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return fmt.Errorf("no se pudo determinar el home: %w", err)
	}
	file := filepath.Join(home, ".profile")
	// $PATH se expansiona al cargar el shell, no aqui: por eso la ruta va
	// literal y $PATH sin expandir dentro de las comillas.
	content := fmt.Sprintf("export PATH=%s", quotePath(dir+":$PATH"))
	if err := applyManagedBlock(file, pathHeader, pathFooter, content, 0, emit); err != nil {
		return err
	}
	current := os.Getenv("PATH")
	for _, entry := range filepath.SplitList(current) {
		if entry == dir {
			return nil
		}
	}
	if current == "" {
		return os.Setenv("PATH", dir)
	}
	return os.Setenv("PATH", dir+string(os.PathListSeparator)+current)
}

// quotePath entrecomilla una ruta para un valor de shell entre comillas
// dobles (escapa las comillas dobles del contenido).
func quotePath(p string) string {
	return `"` + strings.ReplaceAll(p, `"`, `\"`) + `"`
}
