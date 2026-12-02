package main

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

var envName = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]*$`)

func cmdClone(args []string) int {
	dryRun, listOnly, nonInteractive := envFlag("NUI_DRY_RUN"), false, envFlag("NUI_NONINTERACTIVE")
	for _, arg := range args {
		switch arg {
		case "--dry-run":
			dryRun = true
		case "--list":
			listOnly = true
		case "--non-interactive":
			nonInteractive = true
		case "--verbose", "verbose", "v", "--no-color":
		case "-h", "--help":
			fmt.Println("Uso: nui clone [--dry-run] [--list] [--non-interactive] [--verbose] [--no-color]")
			return 0
		default:
			fmt.Fprintf(os.Stderr, "Opcion desconocida: %s\n", arg)
			return 2
		}
	}

	repo := os.Getenv("REPO_DIR")
	if repo == "" {
		repo, _ = os.Getwd()
	}
	config := filepath.Join(repo, "config", "repos.txt")
	choices, err := readRepoChoices(config)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	if len(choices) == 0 {
		fmt.Printf("No hay repositorios en %s\n", config)
		return 0
	}
	if listOnly {
		for _, c := range choices {
			fmt.Printf("%s/%s\n", c.group, c.name)
		}
		return 0
	}
	if _, err := exec.LookPath("git"); err != nil {
		fmt.Fprintln(os.Stderr, "Se requiere git para clonar repositorios.")
		return 1
	}

	selected, panel, err := selectedRepos(choices, nonInteractive)
	if err != nil {
		if panel {
			fmt.Println("##log " + err.Error())
		} else {
			fmt.Fprintln(os.Stderr, err)
		}
		return 1
	}
	if panel {
		if selected.skip {
			fmt.Println("##log Clonado omitido por el usuario.")
			return 0
		}
		if len(selected.entries) == 0 {
			fmt.Println("##log No se selecciono ningun repositorio.")
			return 0
		}
	} else if len(selected.entries) == 0 {
		for _, c := range choices {
			fmt.Printf("%s/%s\n", c.group, c.name)
		}
		return 0
	}

	home, _ := os.UserHomeDir()
	base := os.Getenv("REPOS_BASE")
	if base == "" {
		base = filepath.Join(home, "Documents", "Repositorios")
	}
	logs := os.Getenv("LOG_DIR")
	if logs == "" {
		logs = filepath.Join(home, ".local", "state", "enviroment-dotfiles", "logs")
	}
	knownHosts := filepath.Join(repo, "config", "ssh", "known_hosts")
	if !dryRun {
		if _, err := os.Stat(knownHosts); err != nil {
			fmt.Fprintf(os.Stderr, "known_hosts no disponible: %s\n", knownHosts)
			return 1
		}
		for _, folder := range []string{"Centerware", "Slingshot", "Common"} {
			if err := os.MkdirAll(filepath.Join(base, folder), 0o755); err != nil {
				fmt.Fprintln(os.Stderr, err)
				return 1
			}
		}
	}

	failed := false
	for _, entry := range selected.entries {
		choice, ok := findChoice(choices, entry)
		if !ok {
			cloneOutput(panel, "Entrada de repositorio invalida, se omite: "+entry)
			continue
		}
		folder := repoFolder(base, choice)
		dest := filepath.Join(folder, choice.name)
		if dryRun {
			cloneOutput(panel, fmt.Sprintf("[dry-run] git clone git@bitbucket-nuxiba:nuxibatechnologies/%s.git %s", choice.name, dest))
			continue
		}
		if _, err := os.Stat(filepath.Join(dest, ".git")); err == nil {
			cloneOutput(panel, "Ya existe: "+dest)
			continue
		}
		if _, err := os.Stat(dest); err == nil {
			cloneOutput(panel, "Destino existe y no es un clon git; se omite: "+dest)
			failed = true
			continue
		}
		if err := os.MkdirAll(logs, 0o700); err != nil {
			cloneOutput(panel, "No se pudo crear el directorio de logs: "+err.Error())
			failed = true
			continue
		}
		_ = os.Chmod(logs, 0o700)
		rotateCloneLogs(logs)
		logFile, err := os.CreateTemp(logs, "clone-"+time.Now().Format("20060102-150405")+"-*.log")
		if err != nil {
			cloneOutput(panel, "No se pudo crear el log: "+err.Error())
			failed = true
			continue
		}
		logPath := logFile.Name()
		cloneOutput(panel, "Clonando "+choice.name+" en "+folder+"...")
		stage, err := os.MkdirTemp(folder, ".nui-clone-"+choice.name+"-")
		if err != nil {
			_ = logFile.Close()
			cloneOutput(panel, "No se pudo preparar el clon temporal: "+err.Error())
			failed = true
			continue
		}
		stageCheckout := filepath.Join(stage, "checkout")
		ctx, cancel := context.WithTimeout(context.Background(), cloneTimeout())
		step := &stepIO{ctx: ctx, env: os.Environ(), emit: func(line string) {
			_, _ = fmt.Fprintln(logFile, line)
			cloneOutput(panel, strings.TrimPrefix(line, "##log "))
		}}
		cloneSpec := gitCloneSpec{
			URL:            "git@bitbucket-nuxiba:nuxibatechnologies/" + choice.name + ".git",
			Dest:           stageCheckout,
			Depth:          0,
			KnownHostsFile: knownHosts,
		}
		err = runGitClone(ctx, cloneSpec, step)
		cancel()
		_ = logFile.Close()
		if err == nil {
			if _, statErr := os.Lstat(dest); statErr == nil {
				err = fmt.Errorf("el destino apareció durante el clonado: %s", dest)
			} else {
				err = os.Rename(stageCheckout, dest)
			}
		}
		_ = os.RemoveAll(stage)
		if err != nil {
			cloneOutput(panel, fmt.Sprintf("Fallo clonando %s (log: %s): %v", choice.name, logPath, err))
			failed = true
			continue
		}
		cloneOutput(panel, choice.name+" clonado")
	}
	cloneOutput(panel, "Proceso de clonado finalizado")
	if failed {
		return 1
	}
	return 0
}

func rotateCloneLogs(dir string) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return
	}
	var names []string
	for _, entry := range entries {
		if !entry.IsDir() && strings.HasPrefix(entry.Name(), "clone-") && strings.HasSuffix(entry.Name(), ".log") {
			names = append(names, entry.Name())
		}
	}
	sort.Strings(names)
	for _, name := range names[:max(0, len(names)-50)] {
		_ = os.Remove(filepath.Join(dir, name))
	}
}

func cloneTimeout() time.Duration {
	seconds := 600
	for _, name := range []string{"CLONE_TIMEOUT", "APT_TIMEOUT"} {
		if raw := os.Getenv(name); raw != "" {
			var n int
			if _, err := fmt.Sscanf(raw, "%d", &n); err == nil && n > 0 {
				seconds = n
				break
			}
		}
	}
	return time.Duration(seconds) * time.Second
}

func repoFolder(base string, c repoChoice) string {
	switch {
	case c.group == "Centerware" || strings.HasPrefix(c.group, "Centerware"):
		return filepath.Join(base, "Centerware")
	case strings.HasPrefix(c.group, "Slingshot") || strings.HasPrefix(c.group, "Reminder"):
		return filepath.Join(base, "Slingshot")
	case strings.HasPrefix(c.group, "Common"):
		return filepath.Join(base, "Common")
	case strings.HasPrefix(c.name, "cw-"):
		return filepath.Join(base, "Centerware")
	case strings.HasPrefix(c.name, "slingshot-") || strings.HasPrefix(c.name, "reminder") || strings.HasPrefix(c.name, "rm-"):
		return filepath.Join(base, "Slingshot")
	default:
		return filepath.Join(base, "Common")
	}
}

type selectedRepoSet struct {
	entries []string
	skip    bool
}

func selectedRepos(choices []repoChoice, nonInteractive bool) (selectedRepoSet, bool, error) {
	resultPath := os.Getenv("NUI_STEP_RESULT")
	if resultPath != "" {
		data, err := os.ReadFile(resultPath)
		if err != nil {
			return selectedRepoSet{}, true, err
		}
		values, err := parseNuiStepResult(string(data))
		if err != nil {
			return selectedRepoSet{}, true, err
		}
		if values["clonar"] != "true" {
			return selectedRepoSet{skip: true}, true, nil
		}
		return validateSelected(choices, values["repos"]), true, nil
	}
	if nonInteractive || !isTTY(os.Stdin) || !isTTY(os.Stdout) {
		return selectedRepoSet{}, false, nil
	}
	self, err := os.Executable()
	if err != nil {
		return selectedRepoSet{}, false, err
	}
	args := []string{"choose", "--no-limit", "--header", "Selecciona los repos a clonar", "--"}
	for _, c := range choices {
		args = append(args, c.group+"/"+c.name)
	}
	cmd := exec.Command(self, args...)
	cmd.Stdin = os.Stdin
	cmd.Stderr = os.Stderr
	var out bytes.Buffer
	cmd.Stdout = &out
	if err := cmd.Run(); err != nil {
		if errors.Is(err, os.ErrProcessDone) {
			return selectedRepoSet{}, false, nil
		}
		return selectedRepoSet{}, false, err
	}
	return validateSelected(choices, out.String()), false, nil
}

func validateSelected(choices []repoChoice, raw string) selectedRepoSet {
	valid := make(map[string]bool, len(choices))
	for _, c := range choices {
		valid[c.group+"/"+c.name] = true
	}
	var entries []string
	for _, line := range strings.Split(raw, "\n") {
		line = strings.TrimSpace(line)
		if line != "" && valid[line] {
			entries = append(entries, line)
		}
	}
	return selectedRepoSet{entries: entries}
}

// parseNuiStepResult lee solo el formato de asignaciones que genera nui. No
// evalúa shell: los valores se reconstruyen de segmentos entre comillas.
func parseNuiStepResult(content string) (map[string]string, error) {
	values := make(map[string]string)
	for i := 0; i < len(content); {
		for i < len(content) && (content[i] == '\n' || content[i] == '\r' || content[i] == ' ' || content[i] == '\t') {
			i++
		}
		if i == len(content) {
			break
		}
		start := i
		for i < len(content) && content[i] != '=' && content[i] != '\n' && content[i] != '\r' {
			i++
		}
		if i == len(content) || content[i] != '=' {
			return nil, fmt.Errorf("resultado del panel inválido cerca de byte %d", start)
		}
		key := content[start:i]
		if !envName.MatchString(key) {
			return nil, fmt.Errorf("nombre de campo inválido en resultado del panel: %q", key)
		}
		i++
		var value strings.Builder
		segments := 0
		for {
			if i >= len(content) || content[i] != '\'' {
				return nil, fmt.Errorf("valor de %s no está entrecomillado", key)
			}
			i++
			for i < len(content) && content[i] != '\'' {
				value.WriteByte(content[i])
				i++
			}
			if i >= len(content) {
				return nil, fmt.Errorf("comillas sin cerrar en %s", key)
			}
			i++
			segments++
			if i+1 < len(content) && content[i] == '\\' && content[i+1] == '\'' {
				value.WriteByte('\'')
				i += 2
				continue
			}
			break
		}
		if segments == 0 {
			return nil, fmt.Errorf("valor vacío inválido en %s", key)
		}
		if i < len(content) && content[i] != '\n' && content[i] != '\r' {
			return nil, fmt.Errorf("contenido inesperado después de %s", key)
		}
		values[key] = value.String()
	}
	return values, nil
}

func findChoice(choices []repoChoice, entry string) (repoChoice, bool) {
	for _, c := range choices {
		if entry == c.group+"/"+c.name {
			return c, true
		}
	}
	return repoChoice{}, false
}

func cloneOutput(panel bool, msg string) {
	if panel {
		fmt.Println("##log " + msg)
	} else {
		fmt.Println(msg)
	}
}
