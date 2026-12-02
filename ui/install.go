package main

// `nui install` ejecuta planes schema 2 con kinds Go usando el mismo pipeline
// que `nui steps run`. Además honra los modos globales del launcher nativo:
//
//	NUI_PLAIN / -Plain           texto en vez de panel
//	NUI_NONINTERACTIVE           sin prompts (equivale a --non-interactive)
//	NUI_DRY_RUN / -DryRun        imprime el plan sin ejecutar nada
//	NUI_ONLY / --only <texto>    solo los pasos cuyo titulo contiene el texto
//
// El plan por defecto es plan.json junto al binario (o ./plan.json).

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

func cmdInstall(args []string) int {
	planPath := ""
	logDir := os.Getenv("LOG_DIR")
	plain := envFlag("NUI_PLAIN")
	nonInteractive := envFlag("NUI_NONINTERACTIVE")
	dryRun := envFlag("NUI_DRY_RUN")
	only := os.Getenv("NUI_ONLY")
	title := ""

	for i := 0; i < len(args); i++ {
		a := args[i]
		next := func() string {
			i++
			if i >= len(args) {
				return ""
			}
			return args[i]
		}
		switch a {
		case "--plan", "-p":
			planPath = next()
		case "--log-dir":
			logDir = next()
		case "--plain", "-Plain", "--no-panel":
			plain = true
		case "--non-interactive", "-NonInteractive":
			nonInteractive = true
		case "--dry-run", "-DryRun":
			dryRun = true
		case "--only", "-Only":
			only = next()
		case "--title":
			title = next()
		default:
			fmt.Fprintf(os.Stderr, "nui install: opción no soportada: %s\n", a)
			return 2
		}
	}
	if planPath == "" {
		planPath = defaultPlanPath()
	}

	p, err := loadPlan(planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "nui install:", err)
		return 2
	}
	// NUI_ONLY: filtra por titulo del paso. No resuelve
	// dependencias entre pasos, igual que ahi.
	if only != "" {
		var kept []planStep
		for _, ps := range p.Steps {
			if strings.Contains(ps.Title, only) {
				kept = append(kept, ps)
			}
		}
		if len(kept) == 0 {
			fmt.Fprintf(os.Stderr, "nui install: ningún paso coincide con %q\n", only)
			return 2
		}
		p.Steps = kept
	}
	if dryRun {
		printDryRun(p)
		return 0
	}
	return runPlan(p, runOpts{
		logDir:         logDir,
		plain:          plain,
		nonInteractive: nonInteractive,
		title:          title,
	})
}

// envFlag traduce las variables de modo globales (1 o true).
func envFlag(name string) bool {
	v := strings.TrimSpace(os.Getenv(name))
	return v == "1" || strings.EqualFold(v, "true")
}

// defaultPlanPath: plan.json junto al binario si existe (el instalador se
// copia con su plan al lado); si no, ./plan.json del directorio de trabajo.
func defaultPlanPath() string {
	if exe, err := os.Executable(); err == nil {
		p := filepath.Join(filepath.Dir(exe), "plan.json")
		if _, err := os.Stat(p); err == nil {
			return p
		}
	}
	return "plan.json"
}

// kindBrief orden de los parametros que se muestran por kind en el dry-run.
var kindBrief = map[string][]string{
	"require-cmd":   {"names"},
	"run":           {"argv", "cwd", "timeoutSec"},
	"copy":          {"src", "dst"},
	"download":      {"url", "sha256"},
	"extract-gz":    {"src", "dst"},
	"mkdir":         {"path"},
	"managed-block": {"file", "header"},
	"path-add":      {"dir"},
	"git-clone":     {"url", "dest", "ref"},
}

// describeStep resume un kind para el dry-run. No expande variables ni ejecuta nada.
func describeStep(ps planStep) string {
	if ps.Kind == "" {
		return "kind inválido"
	}
	var m map[string]any
	if err := json.Unmarshal(ps.raw, &m); err != nil {
		return ps.Kind
	}
	var parts []string
	for _, k := range kindBrief[ps.Kind] {
		v, ok := m[k]
		if !ok {
			continue
		}
		s := fmt.Sprint(v)
		if s == "" || s == "false" || s == "0" || s == "[]" {
			continue
		}
		parts = append(parts, fmt.Sprintf("%s=%s", k, s))
	}
	if len(parts) == 0 {
		return ps.Kind
	}
	return ps.Kind + " " + strings.Join(parts, " ")
}

// printDryRun imprime el plan sin ejecutar nada (NUI_DRY_RUN / --dry-run).
func printDryRun(p plan) {
	fmt.Println(bannerBox(termWidth(), 0, []string{p.Title + " · DRY-RUN"}))
	fmt.Println()
	for i, ps := range p.Steps {
		fmt.Printf("%2d. %s\n", i+1, ps.Title)
		fmt.Printf("    %s\n", describeStep(ps))
	}
	fmt.Printf("\n%d pasos. No se ha ejecutado nada (dry-run).\n", len(p.Steps))
}
