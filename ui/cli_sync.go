package main

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"time"
)

var privateOpencodePaths = []string{
	"agents/analyze-webrtc-dumps.md", "agents/engine-diagnostic.md", "agents/freeswitch.md",
	"agents/ozeki.md", "agents/ticket-documentation.md", "agents/ticket-instructions.md",
	"docs", "scripts/diagnose", "scripts/webrtc", "scripts/migrate-evidence.py", "memory/nuxiba", "skills/_shared",
	"skills/nuxiba-security-audit", "skills/nuxiba-frontend-security-audit", "nuxibaAGENTS.md",
}

var privatePushPaths = []string{
	"config/opencode", "config/shell", "config/bashrc.d", "config/local-bin",
	"config/local-share", "config/repos.txt",
}

type syncOptions struct {
	mode    string
	dryRun  bool
	delete  bool
	verbose bool
}

func cmdSync(args []string) int {
	opts := syncOptions{mode: "pull", dryRun: envFlag("NUI_DRY_RUN")}
	for _, arg := range args {
		switch arg {
		case "pull", "push", "doctor":
			opts.mode = arg
		case "--dry-run":
			opts.dryRun = true
		case "--delete":
			opts.delete = true
		case "--verbose", "verbose", "v":
			opts.verbose = true
		case "--non-interactive", "--no-color":
		case "-h", "--help":
			fmt.Println("Uso: nui sync [pull|push|doctor] [--dry-run] [--delete] [--verbose]")
			return 0
		default:
			fmt.Fprintf(os.Stderr, "Argumento desconocido: %s\n", arg)
			return 2
		}
	}

	home, _ := os.UserHomeDir()
	logs := os.Getenv("LOG_DIR")
	if logs == "" {
		logs = filepath.Join(home, ".local", "state", "enviroment-dotfiles", "logs")
	}
	repo := syncRepoPath()
	if opts.mode == "doctor" {
		return syncDoctor(repo, home)
	}
	if opts.mode == "push" && repo == "" {
		fmt.Fprintln(os.Stderr, "push requiere un repo local (no uses un clon efimero)")
		return 1
	}

	ephemeral := false
	if repo == "" {
		if opts.dryRun {
			url := privateRepoURL()
			if url == "" {
				url = "<repo privado>"
			}
			fmt.Printf("[dry-run] git clone --depth 50 %s <tmp>\n", url)
			return 0
		}
		var err error
		repo, err = clonePrivateTemp(logs)
		if err != nil {
			fmt.Fprintln(os.Stderr, "No se pudo clonar el repo privado:", err)
			return 1
		}
		ephemeral = true
		defer os.RemoveAll(repo)
	}

	lock, err := acquireSyncLock(logs)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 1
	}
	defer releaseSyncLock(lock)

	if opts.mode == "pull" {
		if err := seedKnownHosts(repo, home, opts); err != nil {
			fmt.Fprintln(os.Stderr, err)
			return 1
		}
		if !ephemeral {
			if opts.dryRun {
				syncSay("[dry-run] git -C " + repo + " pull --rebase --autostash")
			} else if err := gitLines(context.Background(), syncEmitter, "-C", repo, "pull", "--rebase", "--autostash"); err != nil {
				syncSay("[WARN] git pull fallo; revisa acceso SSH o conflictos: " + err.Error())
			}
		} else if opts.dryRun {
			syncSay("[dry-run] git pull omitido (clon efimero)")
		}
		return syncPull(repo, home, opts)
	}
	return syncPush(repo, home, opts)
}

func syncRepoPath() string {
	candidates := []string{os.Getenv("REPO_DIR")}
	if wd, err := os.Getwd(); err == nil {
		for dir := wd; ; dir = filepath.Dir(dir) {
			candidates = append(candidates, dir)
			if filepath.Dir(dir) == dir {
				break
			}
		}
	}
	for _, dir := range candidates {
		if dir == "" {
			continue
		}
		if _, err := os.Stat(filepath.Join(dir, ".git")); err == nil {
			return dir
		}
	}
	return ""
}

// shortcut: un lock de proceso muerto necesita borrado manual; si ocurren locks
// stale repetidos, añadir verificacion portable del PID antes de rechazar.
func acquireSyncLock(logDir string) (string, error) {
	path := filepath.Join(logDir, "state", "sync-private.lock")
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return "", fmt.Errorf("no se pudo crear el directorio de lock: %w", err)
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return "", fmt.Errorf("ya hay otro sync-private en ejecucion (o existe un lock stale: %s)", path)
	}
	_, _ = fmt.Fprintf(f, "%d\n", os.Getpid())
	_ = f.Close()
	return path, nil
}

func releaseSyncLock(path string) { _ = os.Remove(path) }

func clonePrivateTemp(logDir string) (string, error) {
	if _, err := exec.LookPath("git"); err != nil {
		return "", fmt.Errorf("git no esta instalado")
	}
	if err := os.MkdirAll(logDir, 0o700); err != nil {
		return "", err
	}
	dir, err := os.MkdirTemp("", "nui-private-")
	if err != nil {
		return "", err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
	defer cancel()
	url := privateRepoURL()
	if url == "" {
		return "", fmt.Errorf("define NUI_REPO_URL o ejecuta desde el checkout privado")
	}
	cmd := exec.CommandContext(ctx, "git", "clone", "--depth", "50", url, dir)
	cmd.Env = append(os.Environ(), "GIT_TERMINAL_PROMPT=0", "GIT_SSH_COMMAND=ssh -o BatchMode=yes -o StrictHostKeyChecking=yes")
	var log bytes.Buffer
	cmd.Stdout, cmd.Stderr = &log, &log
	if err := cmd.Run(); err != nil {
		_ = os.RemoveAll(dir)
		return "", fmt.Errorf("%w: %s", err, tailTextLines(log.String(), 10))
	}
	return dir, nil
}

func seedKnownHosts(repo, home string, opts syncOptions) error {
	src := filepath.Join(repo, "config", "ssh", "known_hosts")
	pinned, err := os.ReadFile(src)
	if err != nil {
		if os.IsNotExist(err) {
			return nil // repos antiguos pueden no traer el pin
		}
		return err
	}
	dst := filepath.Join(home, ".ssh", "known_hosts")
	if opts.dryRun {
		syncSay("[dry-run] fusionar known_hosts fijado en " + dst)
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o700); err != nil {
		return err
	}
	_ = os.Chmod(filepath.Dir(dst), 0o700)
	current, err := os.ReadFile(dst)
	if err != nil && !os.IsNotExist(err) {
		return err
	}
	seen := make(map[string]bool)
	lines := strings.Split(string(current), "\n")
	for _, line := range lines {
		if strings.TrimSpace(line) != "" {
			seen[line] = true
		}
	}
	for _, line := range strings.Split(string(pinned), "\n") {
		if strings.TrimSpace(line) != "" && !seen[line] {
			lines = append(lines, line)
			seen[line] = true
		}
	}
	content := strings.TrimRight(strings.Join(lines, "\n"), "\n") + "\n"
	if _, err := os.Lstat(dst); err == nil {
		if err := copyAny(dst, backupPath(dst), 0, context.Background()); err != nil {
			return fmt.Errorf("respaldo de known_hosts: %w", err)
		}
	}
	if err := writeFileAtomic(dst, content, 0o600); err != nil {
		return err
	}
	_ = os.Chmod(dst, 0o600)
	syncSay("known_hosts fijado instalado")
	return nil
}

func syncPull(repo, home string, opts syncOptions) int {
	opencode := os.Getenv("OPENCODE_DIR")
	if opencode == "" {
		opencode = filepath.Join(home, ".config", "opencode")
	}
	failed := false
	for _, rel := range privateOpencodePaths {
		if err := syncPath(filepath.Join(repo, "config", "opencode", rel), filepath.Join(opencode, rel), opts); err != nil {
			syncSay("[WARN] No se pudo sincronizar: " + rel + ": " + err.Error())
			failed = true
		}
	}
	if runtime.GOOS != "windows" {
		for _, pair := range [][2]string{
			{"config/shell/nuxiba-commands.sh", filepath.Join(home, ".config", "shell", "nuxiba-commands.sh")},
			{"config/bashrc.d/nuxiba.sh", filepath.Join(home, ".config", "bashrc.d", "nuxiba.sh")},
		} {
			if err := syncPath(filepath.Join(repo, pair[0]), pair[1], opts); err != nil {
				syncSay("[WARN] No se pudo sincronizar: " + pair[0] + ": " + err.Error())
				failed = true
			}
		}
	}
	if err := syncLocalBinaries(repo, home, opts); err != nil {
		syncSay("[WARN] No se pudieron sincronizar los binarios: " + err.Error())
		failed = true
	}
	localShare := filepath.Join(repo, "config", "local-share", "aec-unpacker")
	if _, err := os.Stat(localShare); err == nil {
		if err := syncPath(localShare, filepath.Join(home, ".local", "share", "aec-unpacker"), opts); err != nil {
			syncSay("[WARN] No se pudo copiar aec-unpacker: " + err.Error())
			failed = true
		}
	}
	if failed {
		syncSay("Sincronizacion completada con avisos")
		return 1
	}
	syncSay("Sincronizado (pull privado)")
	return 0
}

func syncPath(src, dst string, opts syncOptions) error {
	return syncPathWithBackup(src, dst, opts, true)
}

func syncPathWithBackup(src, dst string, opts syncOptions, backup bool) error {
	if _, err := os.Lstat(src); err != nil {
		if os.IsNotExist(err) {
			return nil // un asset opcional ausente no interrumpe el resto
		}
		return err
	}
	if opts.dryRun {
		syncSay(fmt.Sprintf("[dry-run] copiar %s -> %s", src, dst))
		return nil
	}
	sio := &stepIO{ctx: context.Background(), env: os.Environ(), emit: func(s string) { syncSay(strings.TrimPrefix(s, "##log ")) }}
	return runCopy(context.Background(), copySpec{Src: src, Dst: dst, Backup: backup, Delete: opts.delete}, sio)
}

func syncLocalBinaries(repo, home string, opts syncOptions) error {
	src := filepath.Join(repo, "config", "local-bin")
	files, err := filepath.Glob(filepath.Join(src, "*.gz"))
	if err != nil {
		return err
	}
	binDir := filepath.Join(home, ".local", "bin")
	for _, compressed := range files {
		name := filepath.Base(compressed)
		windowsBin := strings.HasSuffix(name, ".exe.gz")
		if (runtime.GOOS == "windows") != windowsBin {
			continue
		}
		destName := strings.TrimSuffix(name, ".gz")
		dest := filepath.Join(binDir, destName)
		if opts.dryRun {
			syncSay(fmt.Sprintf("[dry-run] instalar %s -> %s", name, dest))
			continue
		}
		if err := verifyBinaryChecksum(compressed); err != nil {
			return fmt.Errorf("checksum %s: %w", name, err)
		}
		if err := installGzipBinary(compressed, dest); err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
	}
	// No se instala SHA256SUMS como si fuera un ejecutable.
	return nil
}

func verifyBinaryChecksum(path string) error {
	sumsPath := filepath.Join(filepath.Dir(path), "SHA256SUMS")
	data, err := os.ReadFile(sumsPath)
	if err != nil {
		return fmt.Errorf("no se pudo leer %s: %w", sumsPath, err)
	}
	want := ""
	base := filepath.Base(path)
	for _, line := range strings.Split(string(data), "\n") {
		fields := strings.Fields(line)
		if len(fields) == 2 && fields[1] == base {
			want = strings.ToLower(fields[0])
			break
		}
	}
	if len(want) != sha256.Size*2 {
		return fmt.Errorf("no hay hash válido para %s", base)
	}
	content, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	got := sha256.Sum256(content)
	if hex.EncodeToString(got[:]) != want {
		return fmt.Errorf("hash no coincide")
	}
	return nil
}

func installGzipBinary(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	gz, err := gzip.NewReader(in)
	if err != nil {
		return err
	}
	defer gz.Close()
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}
	if _, err := os.Lstat(dst); err == nil {
		if err := copyAny(dst, backupPath(dst), 0, context.Background()); err != nil {
			return fmt.Errorf("respaldo de %s: %w", dst, err)
		}
	}
	tmp, err := os.CreateTemp(filepath.Dir(dst), ".nui-install-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	if _, err := io.Copy(tmp, gz); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Chmod(0o755); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	return os.Rename(tmp.Name(), dst)
}

func syncPush(repo, home string, opts syncOptions) int {
	if _, err := exec.Command("git", "-C", repo, "rev-parse", "--git-dir").Output(); err != nil {
		fmt.Fprintln(os.Stderr, "push requiere un repo git local")
		return 1
	}
	if !opts.dryRun {
		if err := exec.Command("git", "-C", repo, "diff", "--cached", "--quiet").Run(); err != nil {
			fmt.Fprintln(os.Stderr, "hay cambios ya staged; no se mezclan con sync push")
			return 1
		}
	}
	opencode := os.Getenv("OPENCODE_DIR")
	if opencode == "" {
		opencode = filepath.Join(home, ".config", "opencode")
	}
	failed := false
	for _, rel := range privateOpencodePaths {
		if err := syncPathWithBackup(filepath.Join(opencode, rel), filepath.Join(repo, "config", "opencode", rel), opts, false); err != nil {
			syncSay("[WARN] No se pudo preparar: " + rel + ": " + err.Error())
			failed = true
		}
	}
	if runtime.GOOS != "windows" {
		for _, pair := range [][2]string{
			{filepath.Join(home, ".config", "shell", "nuxiba-commands.sh"), filepath.Join(repo, "config", "shell", "nuxiba-commands.sh")},
			{filepath.Join(home, ".config", "bashrc.d", "nuxiba.sh"), filepath.Join(repo, "config", "bashrc.d", "nuxiba.sh")},
		} {
			if err := syncPathWithBackup(pair[0], pair[1], opts, false); err != nil {
				syncSay("[WARN] No se pudo preparar: " + pair[0] + ": " + err.Error())
				failed = true
			}
		}
	}
	if err := syncLocalBinariesToRepo(repo, home, opts); err != nil {
		syncSay("[WARN] No se pudieron preparar los binarios: " + err.Error())
		failed = true
	}
	if err := syncPathWithBackup(filepath.Join(home, ".local", "share", "aec-unpacker"), filepath.Join(repo, "config", "local-share", "aec-unpacker"), opts, false); err != nil {
		syncSay("[WARN] No se pudo preparar aec-unpacker: " + err.Error())
		failed = true
	}
	if failed {
		return 1
	}
	if opts.dryRun {
		syncSay("[dry-run] git add -- " + strings.Join(privatePushPaths, " "))
		syncSay("[dry-run] git commit y git push")
		return 0
	}
	args := append([]string{"-C", repo, "add", "--"}, privatePushPaths...)
	if out, err := exec.Command("git", args...).CombinedOutput(); err != nil {
		fmt.Fprintf(os.Stderr, "git add: %v: %s\n", err, out)
		return 1
	}
	if err := exec.Command("git", "-C", repo, "diff", "--cached", "--quiet").Run(); err == nil {
		syncSay("Nada que commitear")
		return 0
	}
	stamp := time.Now().UTC().Format("2006-01-02T15:04:05Z")
	if out, err := exec.Command("git", "-C", repo, "commit", "-m", "sync: "+stamp).CombinedOutput(); err != nil {
		fmt.Fprintf(os.Stderr, "git commit: %v: %s\n", err, out)
		return 1
	}
	push := exec.Command("git", "-C", repo, "push")
	push.Env = gitEnvironment(repo)
	if out, err := push.CombinedOutput(); err != nil {
		fmt.Fprintf(os.Stderr, "git push: %v: %s\n", err, out)
		return 1
	}
	syncSay("Sincronizado (push privado)")
	return 0
}

func syncLocalBinariesToRepo(repo, home string, opts syncOptions) error {
	binDir := filepath.Join(home, ".local", "bin")
	for _, src := range mustGlob(filepath.Join(repo, "config", "local-bin", "*.gz")) {
		name := filepath.Base(src)
		binName := strings.TrimSuffix(name, ".gz")
		if (runtime.GOOS == "windows") != strings.HasSuffix(binName, ".exe") {
			continue
		}
		if opts.dryRun {
			syncSay("[dry-run] actualizar repo/config/local-bin/" + name)
			continue
		}
		installed := filepath.Join(binDir, binName)
		if _, err := os.Stat(installed); err != nil {
			continue
		}
		if err := gzipFile(installed, src); err != nil {
			return err
		}
	}
	if !opts.dryRun {
		return updateSums(filepath.Join(repo, "config", "local-bin"))
	}
	return nil
}

func gzipFile(src, dst string) error {
	if _, err := os.Lstat(dst); err == nil {
		if err := copyAny(dst, backupPath(dst), 0, context.Background()); err != nil {
			return fmt.Errorf("respaldo de %s: %w", dst, err)
		}
	}
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	tmp := dst + ".nui-part"
	out, err := os.Create(tmp)
	if err != nil {
		return err
	}
	zw := gzip.NewWriter(out)
	zw.Name = ""
	zw.ModTime = time.Time{}
	_, copyErr := io.Copy(zw, in)
	closeErr := zw.Close()
	fileErr := out.Close()
	if copyErr != nil {
		_ = os.Remove(tmp)
		return copyErr
	}
	if closeErr != nil {
		_ = os.Remove(tmp)
		return closeErr
	}
	if fileErr != nil {
		_ = os.Remove(tmp)
		return fileErr
	}
	return os.Rename(tmp, dst)
}

func updateSums(dir string) error {
	files := mustGlob(filepath.Join(dir, "*.gz"))
	sort.Strings(files)
	var b strings.Builder
	for _, path := range files {
		data, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		sum := sha256.Sum256(data)
		fmt.Fprintf(&b, "%s  %s\n", hex.EncodeToString(sum[:]), filepath.Base(path))
	}
	path := filepath.Join(dir, "SHA256SUMS")
	if _, err := os.Lstat(path); err == nil {
		if err := copyAny(path, backupPath(path), 0, context.Background()); err != nil {
			return fmt.Errorf("respaldo de SHA256SUMS: %w", err)
		}
	}
	return writeFileAtomic(path, b.String(), 0o644)
}

func mustGlob(pattern string) []string {
	matches, _ := filepath.Glob(pattern)
	return matches
}

func syncDoctor(repo, home string) int {
	fmt.Println("Doctor privado (Nuxiba)")
	for _, cmd := range []string{"git", "curl", pythonCommandName(), "rsync", "dotnet"} {
		if _, err := exec.LookPath(cmd); err == nil {
			fmt.Printf("[OK] %s instalado\n", cmd)
		} else {
			fmt.Printf("[WARN] %s no instalado\n", cmd)
		}
	}
	if repo != "" && nestedDiagnose(repo) {
		fmt.Println("[ERROR] directorios anidados diagnose/diagnose en el repo")
		return 1
	}
	if repo != "" && trackedPycache(repo) {
		fmt.Println("[ERROR] __pycache__ versionado en git")
		return 1
	}
	if _, err := os.Stat(filepath.Join(home, ".opencode", "scripts", "diagnose")); err == nil {
		fmt.Println("[OK] scripts de diagnostico instalados")
	} else {
		fmt.Println("[WARN] scripts de diagnostico no instalados")
	}
	if _, err := os.Stat(filepath.Join(home, ".local", "share", "aec-unpacker", "unpack_aecdump")); err == nil {
		fmt.Println("[OK] aec-unpacker instalado")
	} else {
		fmt.Println("[WARN] aec-unpacker no instalado")
	}
	return 0
}

func syncEmitter(line string) { fmt.Println(line) }

func syncSay(message string) {
	if os.Getenv("NUI_STATE_DIR") != "" {
		fmt.Println("##log " + message)
	} else {
		fmt.Println(message)
	}
}

func gitLines(ctx context.Context, emit func(string), args ...string) error {
	cmd := exec.CommandContext(ctx, "git", args...)
	repo := ""
	if len(args) > 1 && args[0] == "-C" {
		repo = args[1]
	}
	cmd.Env = gitEnvironment(repo)
	var output bytes.Buffer
	cmd.Stdout, cmd.Stderr = &output, &output
	err := cmd.Run()
	for _, line := range strings.Split(strings.TrimSpace(output.String()), "\n") {
		if line != "" {
			emit(line)
		}
	}
	return err
}

func gitEnvironment(repo string) []string {
	ssh := "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes"
	if repo != "" {
		knownHosts := filepath.Join(repo, "config", "ssh", "known_hosts")
		if _, err := os.Stat(knownHosts); err == nil {
			ssh += " -o UserKnownHostsFile=" + strconv.Quote(filepath.ToSlash(knownHosts))
		}
	}
	return append(os.Environ(), "GIT_TERMINAL_PROMPT=0", "GIT_SSH_COMMAND="+ssh)
}

func tailTextLines(s string, n int) string {
	lines := strings.Split(strings.TrimSpace(s), "\n")
	if len(lines) > n {
		lines = lines[len(lines)-n:]
	}
	return strings.TrimSpace(strings.Join(lines, "\n"))
}
