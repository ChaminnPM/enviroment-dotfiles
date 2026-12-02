package main

// Kinds nativos del schema v2: pasos que nui ejecuta en Go, sin bash/pwsh.
// Cada paso declara un kind con sus parámetros. La validación ocurre al cargar
// el plan (loadPlan -> validateStep), antes de tocar nada.

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"maps"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

const schemaNative = 2 // kind + parametros en Go

func stepSchema(p plan, i int) int {
	if p.Steps[i].Schema > 0 {
		return p.Steps[i].Schema
	}
	return p.Schema
}

func isNativeStep(p plan, i int) bool { return stepSchema(p, i) == schemaNative }

// validateStep rechaza contratos que requieran interpretar texto como shell.
func validateStep(p plan, i int) error {
	s := p.Steps[i]
	sch := stepSchema(p, i)
	if sch != schemaNative {
		return fmt.Errorf("paso %d: schema no soportado: %d (se requiere %d; los planes de shell legacy ya no se ejecutan)", i+1, sch, schemaNative)
	}
	if s.Cmd != "" {
		return fmt.Errorf("paso %d: schema 2 no admite \"cmd\"; declara \"kind\" con sus parámetros", i+1)
	}
	if s.Kind == "" {
		return fmt.Errorf("paso %d: schema 2 sin \"kind\"", i+1)
	}
	if s.Interactive {
		return fmt.Errorf("paso %d: schema 2 no admite \"interactive\"", i+1)
	}
	k, ok := kinds[s.Kind]
	if !ok {
		return fmt.Errorf("paso %d: kind desconocido: %q (válidos: %s)", i+1, s.Kind, strings.Join(kindNames(), ", "))
	}
	if err := k.check(s.raw); err != nil {
		return fmt.Errorf("paso %d (%s): %w", i+1, s.Kind, err)
	}
	return nil
}

// kindNames lista los kinds disponibles en orden estable (para los errores).
func kindNames() []string {
	return slices.Sorted(maps.Keys(kinds))
}

// ---------------------------------------------------------------- entorno

// stepIO es el entorno de ejecucion de un paso nativo: cancelacion,
// entorno, logs y registro del
// subprocesso para que el panel pueda matarlo.
type stepIO struct {
	ctx  context.Context
	env  []string
	emit func(string)
	// hook registra cada subprocesso tras Start y devuelve la limpieza;
	// nil en modo texto (sin panel que cancelar).
	hook func(c *exec.Cmd) func()
}

// start arranca c, lo enlaza a la plataforma, lo registra para cancelarlo y
// espera su finalizacion (mata su grupo si ctx se cancela).
func (s *stepIO) start(ctx context.Context, c *exec.Cmd) error {
	if err := c.Start(); err != nil {
		return err
	}
	attachProc(c)
	var cleanup func()
	if s.hook != nil {
		cleanup = s.hook(c)
	}
	defer func() {
		if cleanup != nil {
			cleanup()
		}
	}()
	return waitCancel(ctx, c)
}

// runKind ejecuta el kind del paso. Cada kind escribe por sio.emit.
func runKind(ps planStep, sio *stepIO) error {
	k, ok := kinds[ps.Kind]
	if !ok {
		return fmt.Errorf("kind desconocido: %s", ps.Kind)
	}
	if sio.ctx == nil {
		sio.ctx = context.Background()
	}
	return k.run(sio.ctx, ps.raw, sio)
}

// kindDef es la definicion de un kind: valida sus parametros al cargar el
// plan y los ejecuta en proceso.
type kindDef struct {
	check func(raw json.RawMessage) error
	run   func(ctx context.Context, raw json.RawMessage, sio *stepIO) error
}

// newKind empareja la funcion de comprobacion (carga) con la de ejecucion,
// ambas sobre el mismo tipo de parametros, para no duplicar el decodificado.
func newKind[T any](check func(T) error, run func(context.Context, T, *stepIO) error) kindDef {
	decode := func(raw json.RawMessage) (T, error) {
		var v T
		if len(raw) == 0 {
			return v, errors.New("faltan los parámetros del kind")
		}
		if err := json.Unmarshal(raw, &v); err != nil {
			return v, fmt.Errorf("parámetros inválidos: %w", err)
		}
		if check != nil {
			if err := check(v); err != nil {
				return v, err
			}
		}
		return v, nil
	}
	return kindDef{
		check: func(raw json.RawMessage) error {
			_, err := decode(raw)
			return err
		},
		run: func(ctx context.Context, raw json.RawMessage, sio *stepIO) error {
			v, err := decode(raw)
			if err != nil {
				return err
			}
			return run(ctx, v, sio)
		},
	}
}

// kinds es el registro de primitivas nativas. Añadir un kind es añadir su
// spec + check + run aqui (y su test en kinds_test.go).
var kinds = map[string]kindDef{
	"require-cmd":   newKind(checkRequireCmd, runRequireCmd),
	"run":           newKind(checkRun, runRun),
	"copy":          newKind(checkCopy, runCopy),
	"download":      newKind(checkDownload, runDownload),
	"extract-gz":    newKind(checkExtractGz, runExtractGz),
	"mkdir":         newKind(checkMkdir, runMkdir),
	"managed-block": newKind(checkManagedBlock, runManagedBlock),
	"path-add":      newKind(checkPathAdd, runPathAdd),
	"git-clone":     newKind(checkGitClone, runGitClone),
}

// ------------------------------------------------------------- utilidades

// expandVars sustituye $VAR/${VAR} por su valor del entorno. Es el mismo
// mecanismo que expandPath (os.ExpandEnv): una variable no definida queda
// vacia, y requiredField avisa si eso deja un parametro obligatorio en blanco.
func expandVars(v string) string { return os.ExpandEnv(v) }

// requiredField comprueba que un parametro obligatorio no haya quedado vacio
// tras expandir las variables.
func requiredField(name, v string) error {
	if strings.TrimSpace(v) == "" {
		return fmt.Errorf("%s vacío (o su variable de entorno no está definida)", name)
	}
	return nil
}

// expandMap aplica expandVars a los valores de un mapa env del plan.
func expandMap(m map[string]string) map[string]string {
	if len(m) == 0 {
		return nil
	}
	out := make(map[string]string, len(m))
	for k, v := range m {
		out[k] = expandVars(v)
	}
	return out
}

// mergeEnv parte del entorno del paso y añade (o sobrescribe) las claves.
func mergeEnv(base []string, extra map[string]string) []string {
	if len(extra) == 0 {
		return base
	}
	out := make([]string, 0, len(base)+len(extra))
	for _, kv := range base {
		if i := strings.IndexByte(kv, '='); i > 0 {
			if _, ok := extra[kv[:i]]; ok {
				continue // la gana la del plan
			}
		}
		out = append(out, kv)
	}
	for _, k := range slices.Sorted(maps.Keys(extra)) {
		out = append(out, k+"="+extra[k])
	}
	return out
}

// lineWriter convierte la salida (stdout+stderr) de un hijo en lineas hacia
// el log del paso. Los dos descriptores comparten el writer: exec los une en
// una sola copia, asi que no hay carrera.
type lineWriter struct {
	mu   sync.Mutex
	buf  []byte
	emit func(string)
}

func (w *lineWriter) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	w.buf = append(w.buf, p...)
	for {
		i := bytes.IndexByte(w.buf, '\n')
		if i < 0 {
			break
		}
		line := strings.TrimRight(string(w.buf[:i]), "\r")
		w.buf = w.buf[i+1:]
		if line != "" {
			w.emit(line)
		}
	}
	return len(p), nil
}

// flush entrega la ultima linea si no termino en salto de linea.
func (w *lineWriter) flush() {
	w.mu.Lock()
	defer w.mu.Unlock()
	if line := strings.TrimRight(string(w.buf), "\r"); line != "" {
		w.emit(line)
	}
	w.buf = nil
}

// modeJSON es un permiso en octal: "0644" o "0o644" como texto, o 420 como
// numero (el mismo valor en decimal). Aceptar numero evita que un plan
// escrito a mano falle con una conversión rara.
type modeJSON os.FileMode

func (m *modeJSON) UnmarshalJSON(b []byte) error {
	var s string
	if err := json.Unmarshal(b, &s); err == nil {
		v, err := strconv.ParseUint(strings.TrimPrefix(strings.TrimSpace(s), "0o"), 8, 32)
		if err != nil || v > 0o7777 {
			return fmt.Errorf("mode inválido: %q (octal, p. ej. \"0755\")", s)
		}
		*m = modeJSON(v)
		return nil
	}
	var n uint64
	if err := json.Unmarshal(b, &n); err != nil {
		return errors.New("mode inválido: usa octal en texto, p. ej. \"0644\"")
	}
	*m = modeJSON(n)
	return nil
}

// FileMode devuelve el permiso; 0 significa "no indicado".
func (m modeJSON) FileMode() os.FileMode { return os.FileMode(m) }

// writeFileAtomic escribe via tmp + rename para no dejar el archivo a medias
// si el proceso muere a mitad de escritura; conserva los permisos indicados.
func writeFileAtomic(path, content string, perm os.FileMode) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp := path + ".nui-part"
	if err := os.WriteFile(tmp, []byte(content), perm); err != nil {
		return err
	}
	// WriteFile solo aplica perm al crear el archivo; si tmp ya existia de
	// una ejecucion anterior hay que forzarlos.
	if err := os.Chmod(tmp, perm); err != nil {
		os.Remove(tmp)
		return err
	}
	if err := os.Rename(tmp, path); err != nil {
		os.Remove(tmp)
		return err
	}
	return nil
}

// backupPath devuelve la ruta de respaldo de p con el patron del repo:
// <archivo>.<YYYYMMDD-HHMMSS> (+ .1, .2... si ya existe esa marca).
func backupPath(p string) string {
	base := p + "." + time.Now().Format("20060102-150405")
	dest := base
	for n := 1; ; n++ {
		if _, err := os.Lstat(dest); os.IsNotExist(err) {
			return dest
		}
		dest = fmt.Sprintf("%s.%d", base, n)
	}
}

// ------------------------------------------------------------- kinds

// ---- require-cmd

type requireCmdSpec struct {
	Names []string `json:"names"`
}

func checkRequireCmd(sp requireCmdSpec) error {
	if len(sp.Names) == 0 {
		return errors.New("falta \"names\" (lista de comandos que deben estar en PATH)")
	}
	for i, n := range sp.Names {
		if strings.TrimSpace(n) == "" {
			return fmt.Errorf("names[%d] vacío", i)
		}
	}
	return nil
}

func runRequireCmd(_ context.Context, sp requireCmdSpec, sio *stepIO) error {
	var missing []string
	for _, n := range sp.Names {
		name := strings.TrimSpace(expandVars(n))
		if p, err := exec.LookPath(name); err == nil {
			sio.emit(fmt.Sprintf("##log %s -> %s", name, p))
		} else {
			missing = append(missing, name)
		}
	}
	if len(missing) > 0 {
		return fmt.Errorf("comandos no encontrados en PATH: %s", strings.Join(missing, ", "))
	}
	sio.emit(fmt.Sprintf("##log %d comandos disponibles", len(sp.Names)))
	return nil
}

// ---- run

type runSpec struct {
	Argv       []string          `json:"argv"`
	Cwd        string            `json:"cwd"`
	Env        map[string]string `json:"env"`
	TimeoutSec int               `json:"timeoutSec"`
	Sudo       bool              `json:"sudo"`
}

func checkRun(sp runSpec) error {
	if len(sp.Argv) == 0 {
		return errors.New("falta \"argv\" (comando y argumentos, sin shell)")
	}
	if strings.TrimSpace(sp.Argv[0]) == "" {
		return errors.New("argv[0] vacío")
	}
	if sp.TimeoutSec < 0 {
		return errors.New("timeoutSec no puede ser negativo")
	}
	return nil
}

func runRun(ctx context.Context, sp runSpec, sio *stepIO) error {
	argv := make([]string, len(sp.Argv))
	for i, a := range sp.Argv {
		argv[i] = expandVars(a)
	}
	if err := requiredField("argv[0]", argv[0]); err != nil {
		return err
	}
	cwd := expandPath(sp.Cwd)
	if sp.Cwd != "" {
		if err := requiredField("cwd", cwd); err != nil {
			return err
		}
	}

	// sudo explicito en el plan y solo fuera de Windows y sin root: en
	// Windows no existe y ya como root no aporta nada.
	if sp.Sudo && runtime.GOOS != "windows" && os.Geteuid() != 0 {
		argv = append([]string{"sudo", "-p", ""}, argv...)
	}
	if sp.TimeoutSec > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, time.Duration(sp.TimeoutSec)*time.Second)
		defer cancel()
	}

	c := exec.Command(argv[0], argv[1:]...)
	if cwd != "" {
		c.Dir = cwd
	}
	c.Env = mergeEnv(sio.env, expandMap(sp.Env))
	setProcAttr(c)
	lw := &lineWriter{emit: sio.emit}
	c.Stdout, c.Stderr = lw, lw

	sio.emit("$ " + strings.Join(argv, " "))
	err := sio.start(ctx, c)
	lw.flush()
	if errors.Is(ctx.Err(), context.DeadlineExceeded) {
		return fmt.Errorf("timeout tras %ds: %s", sp.TimeoutSec, strings.Join(argv, " "))
	}
	return err
}

// ---- copy

type copySpec struct {
	Src    string   `json:"src"`
	Dst    string   `json:"dst"`
	Backup bool     `json:"backup"`
	Mode   modeJSON `json:"mode"`
	Delete bool     `json:"delete"`
}

func checkCopy(sp copySpec) error {
	if err := requiredField("src", sp.Src); err != nil {
		return err
	}
	return requiredField("dst", sp.Dst)
}

func runCopy(ctx context.Context, sp copySpec, sio *stepIO) error {
	src, dst := expandPath(sp.Src), expandPath(sp.Dst)
	if err := requiredField("src", src); err != nil {
		return err
	}
	if err := requiredField("dst", dst); err != nil {
		return err
	}
	st, err := os.Lstat(src)
	if err != nil {
		return fmt.Errorf("origen inexistente: %s", src)
	}
	if sp.Backup {
		if _, err := os.Lstat(dst); err == nil {
			b := backupPath(dst)
			if err := copyAny(dst, b, 0, ctx); err != nil {
				return fmt.Errorf("respaldo de %s: %w", dst, err)
			}
			sio.emit(fmt.Sprintf("##log respaldo: %s", b))
		}
	}

	if err := copyAny(src, dst, sp.Mode.FileMode(), ctx); err != nil {
		return err
	}
	if sp.Delete && st.IsDir() {
		if err := mirrorDelete(src, dst, ctx, sio.emit); err != nil {
			return err
		}
	}
	sio.emit(fmt.Sprintf("##log %s -> %s", src, dst))
	return nil
}

// copyAny copia un archivo, un arbol o un enlace segun lo que sea src.
func copyAny(src, dst string, rootMode os.FileMode, ctx context.Context) error {
	st, err := os.Lstat(src)
	if err != nil {
		return fmt.Errorf("origen inexistente: %s", src)
	}
	switch {
	case st.Mode()&fs.ModeSymlink != 0:
		return copySymlink(src, dst)
	case st.IsDir():
		return copyTree(src, dst, rootMode, ctx)
	default:
		return copyFileTo(src, dst, rootMode)
	}
}

// copyTree replica el arbol de src en dst conservando permisos y enlaces.
func copyTree(src, dst string, rootMode os.FileMode, ctx context.Context) error {
	perm := os.FileMode(0o755)
	if si, err := os.Stat(src); err == nil {
		perm = si.Mode().Perm()
	}
	if rootMode != 0 {
		perm = rootMode
	}
	if err := os.MkdirAll(dst, perm); err != nil {
		return err
	}
	return filepath.WalkDir(src, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if err := ctx.Err(); err != nil {
			return err
		}
		rel, err := filepath.Rel(src, p)
		if err != nil {
			return err
		}
		if rel == "." {
			return nil
		}
		target := filepath.Join(dst, rel)
		switch {
		case d.Type()&fs.ModeSymlink != 0:
			return copySymlink(p, target)
		case d.IsDir():
			perm := os.FileMode(0o755)
			if di, err := os.Stat(p); err == nil {
				perm = di.Mode().Perm()
			}
			return os.MkdirAll(target, perm)
		default:
			return copyFileTo(p, target, 0)
		}
	})
}

// copySymlink replica un enlace simbolico (si dst ya existia se sustituye).
func copySymlink(src, dst string) error {
	target, err := os.Readlink(src)
	if err != nil {
		return err
	}
	if _, err := os.Lstat(dst); err == nil {
		if err := os.RemoveAll(dst); err != nil {
			return err
		}
	}
	return os.Symlink(target, dst)
}

// copyFileTo copia un archivo a dst (creando su directorio) con el patron
// tmp + rename; si mode es 0 conserva el permiso del origen.
func copyFileTo(src, dst string, mode os.FileMode) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	si, err := in.Stat()
	if err != nil {
		return err
	}
	perm := si.Mode().Perm()
	if mode != 0 {
		perm = mode
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}
	tmp := dst + ".nui-part"
	out, err := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, perm)
	if err != nil {
		return err
	}
	_, cerr := io.Copy(out, in)
	if cerr == nil {
		cerr = out.Close()
	} else {
		out.Close()
	}
	if cerr != nil {
		os.Remove(tmp)
		return cerr
	}
	if err := os.Chmod(tmp, perm); err != nil {
		os.Remove(tmp)
		return err
	}
	if err := os.Rename(tmp, dst); err != nil {
		os.Remove(tmp)
		return err
	}
	return nil
}

// mirrorDelete borra en dst lo que no viene de src (equivalente a rsync
// --delete). Solo se activa con delete:true; primero se recolectan las
// rutas (borrar durante el recorrido dejaria el arbol a medias).
func mirrorDelete(src, dst string, ctx context.Context, emit func(string)) error {
	keep := map[string]bool{}
	if err := filepath.WalkDir(src, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if rel, rerr := filepath.Rel(src, p); rerr == nil {
			keep[rel] = true
		}
		return nil
	}); err != nil {
		return err
	}
	var stale []string
	if err := filepath.WalkDir(dst, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if err := ctx.Err(); err != nil {
			return err
		}
		rel, rerr := filepath.Rel(dst, p)
		if rerr != nil || rel == "." {
			return nil
		}
		if !keep[rel] {
			stale = append(stale, p)
		}
		return nil
	}); err != nil {
		return err
	}
	for _, p := range stale {
		// Un padre borrado ya se llevo a sus hijos: no reintentar.
		if _, err := os.Lstat(p); err != nil {
			continue
		}
		emit(fmt.Sprintf("##log se borra %s", p))
		if err := os.RemoveAll(p); err != nil {
			return err
		}
	}
	return nil
}

// ---- download

type downloadSpec struct {
	URL    string `json:"url"`
	SHA256 string `json:"sha256"`
	Dst    string `json:"dst"`
}

func checkDownload(sp downloadSpec) error {
	if err := requiredField("url", sp.URL); err != nil {
		return err
	}
	// Con variable ($MIRROR) el esquema se comprueba ya expandido, en run.
	if !strings.Contains(sp.URL, "$") {
		u, err := url.Parse(sp.URL)
		if err != nil || (u.Scheme != "http" && u.Scheme != "https") {
			return fmt.Errorf("url debe ser http(s): %q", sp.URL)
		}
	}
	// Con variable ($SHA) la comprobacion se hace ya expandido, en run.
	if sp.SHA256 != "" && !strings.Contains(sp.SHA256, "$") {
		return checkSHA256(sp.SHA256)
	}
	return nil
}

func checkSHA256(v string) error {
	if len(v) != sha256.Size*2 {
		return fmt.Errorf("sha256 inválido: %q (%d caracteres, deben ser 64 hex)", v, len(v))
	}
	if _, err := hex.DecodeString(v); err != nil {
		return fmt.Errorf("sha256 inválido: %q (no es hexadecimal)", v)
	}
	return nil
}

func runDownload(ctx context.Context, sp downloadSpec, sio *stepIO) error {
	rawURL := expandVars(sp.URL)
	if err := requiredField("url", rawURL); err != nil {
		return err
	}
	u, err := url.Parse(rawURL)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") {
		return fmt.Errorf("url debe ser http(s): %q", rawURL)
	}
	dst := expandVars(sp.Dst)
	if dst == "" {
		// Sin dst explicito se usa el nombre del archivo de la url en el
		// directorio de trabajo del proceso.
		dst = filepath.Base(u.Path)
		if dst == "." || dst == "/" {
			return errors.New("dst vacío y la url no tiene nombre de archivo")
		}
	}
	dst = expandPath(dst)
	want := strings.ToLower(strings.TrimSpace(expandVars(sp.SHA256)))
	if want != "" {
		if err := checkSHA256(want); err != nil {
			return err
		}
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}

	var lastErr error
	for attempt := 1; attempt <= downloadAttempts; attempt++ {
		if attempt > 1 {
			sio.emit(fmt.Sprintf("##log reintento %d/%d: %v", attempt, downloadAttempts, lastErr))
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(time.Duration(attempt-1) * time.Second):
			}
		}
		n, err := downloadOnce(ctx, rawURL, dst, want)
		if err == nil {
			sio.emit(fmt.Sprintf("##log %s (%d bytes, sha256 ok) -> %s", filepath.Base(dst), n, dst))
			return nil
		}
		if errors.Is(err, errChecksum) {
			return err // reintentar no arregla un checksum malo
		}
		lastErr = err
	}
	return fmt.Errorf("descarga fallida tras %d intentos: %w", downloadAttempts, lastErr)
}

const downloadAttempts = 3

var errChecksum = errors.New("checksum sha256 incorrecto")

// downloadOnce baja la url a dst.tmp, verifica sha256 si viene y renombra.
func downloadOnce(ctx context.Context, rawURL, dst, want string) (int64, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return 0, err
	}
	client := &http.Client{Timeout: 10 * time.Minute}
	resp, err := client.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		return 0, fmt.Errorf("HTTP %d desde %s", resp.StatusCode, rawURL)
	}
	tmp := dst + ".nui-part"
	out, err := os.Create(tmp)
	if err != nil {
		return 0, err
	}
	h := sha256.New()
	n, err := io.Copy(io.MultiWriter(out, h), resp.Body)
	if cerr := out.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		os.Remove(tmp)
		return 0, err
	}
	if want != "" {
		if got := hex.EncodeToString(h.Sum(nil)); got != want {
			os.Remove(tmp)
			return 0, fmt.Errorf("%w: %s (esperado %s)", errChecksum, got, want)
		}
	}
	if err := os.Rename(tmp, dst); err != nil {
		os.Remove(tmp)
		return 0, err
	}
	return n, nil
}

// ---- extract-gz

type extractGzSpec struct {
	Src  string   `json:"src"`
	Dst  string   `json:"dst"`
	Mode modeJSON `json:"mode"`
}

func checkExtractGz(sp extractGzSpec) error {
	if err := requiredField("src", sp.Src); err != nil {
		return err
	}
	return requiredField("dst", sp.Dst)
}

func runExtractGz(_ context.Context, sp extractGzSpec, sio *stepIO) error {
	src, dst := expandPath(sp.Src), expandPath(sp.Dst)
	if err := requiredField("src", src); err != nil {
		return err
	}
	if err := requiredField("dst", dst); err != nil {
		return err
	}
	in, err := os.Open(src)
	if err != nil {
		return fmt.Errorf("no se pudo abrir %s: %w", src, err)
	}
	defer in.Close()
	zr, err := gzip.NewReader(in)
	if err != nil {
		return fmt.Errorf("%s no es un gzip válido: %w", src, err)
	}
	defer zr.Close()

	perm := os.FileMode(0o644)
	if m := sp.Mode.FileMode(); m != 0 {
		perm = m
	}
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}
	tmp := dst + ".nui-part"
	out, err := os.OpenFile(tmp, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, perm)
	if err != nil {
		return err
	}
	_, cerr := io.Copy(out, zr)
	if cerr == nil {
		cerr = out.Close()
	} else {
		out.Close()
	}
	if cerr != nil {
		os.Remove(tmp)
		return cerr
	}
	if err := os.Chmod(tmp, perm); err != nil {
		os.Remove(tmp)
		return err
	}
	if err := os.Rename(tmp, dst); err != nil {
		os.Remove(tmp)
		return err
	}
	sio.emit(fmt.Sprintf("##log extraído %s -> %s", src, dst))
	return nil
}

// ---- mkdir

type mkdirSpec struct {
	Path string   `json:"path"`
	Mode modeJSON `json:"mode"`
}

func checkMkdir(sp mkdirSpec) error {
	return requiredField("path", sp.Path)
}

func runMkdir(_ context.Context, sp mkdirSpec, sio *stepIO) error {
	path := expandPath(sp.Path)
	if err := requiredField("path", path); err != nil {
		return err
	}
	if st, err := os.Stat(path); err == nil && !st.IsDir() {
		return fmt.Errorf("%s existe y no es un directorio", path)
	}
	perm := os.FileMode(0o755)
	if m := sp.Mode.FileMode(); m != 0 {
		perm = m
	}
	if err := os.MkdirAll(path, perm); err != nil {
		return err
	}
	sio.emit(fmt.Sprintf("##log directorio listo: %s", path))
	return nil
}

// ---- managed-block

type managedBlockSpec struct {
	File    string   `json:"file"`
	Header  string   `json:"header"`
	Footer  string   `json:"footer"`
	Content string   `json:"content"`
	Mode    modeJSON `json:"mode"`
}

func checkManagedBlock(sp managedBlockSpec) error {
	if err := requiredField("file", sp.File); err != nil {
		return err
	}
	if err := requiredField("header", sp.Header); err != nil {
		return err
	}
	if err := requiredField("footer", sp.Footer); err != nil {
		return err
	}
	return requiredField("content", sp.Content)
}

func runManagedBlock(_ context.Context, sp managedBlockSpec, sio *stepIO) error {
	file := expandPath(sp.File)
	if err := requiredField("file", file); err != nil {
		return err
	}
	return applyManagedBlock(file, expandVars(sp.Header), expandVars(sp.Footer),
		expandVars(sp.Content), sp.Mode.FileMode(), sio.emit)
}

// applyManagedBlock inserta (o actualiza) un bloque delimitado por header y
// footer en file sin tocar el resto:
//   - no existia: se crea con el modo indicado (o 0644);
//   - el bloque esta completo: se sustituye solo si el contenido cambio;
//   - header sin footer (o footer sin header): se falla sin modificar nada.
//
// Los permisos del archivo existente se conservan siempre, y si file es un
// symlink se escribe en el archivo real: rename reemplazaria el enlace.
func applyManagedBlock(file, header, footer, content string, mode os.FileMode, emit func(string)) error {
	if emit == nil {
		emit = func(string) {}
	}
	if real, err := filepath.EvalSymlinks(file); err == nil {
		file = real
	}
	block := header + "\n" + strings.TrimRight(content, "\n") + "\n" + footer
	orig, err := os.ReadFile(file)
	if err != nil && !os.IsNotExist(err) {
		return fmt.Errorf("no se pudo leer %s: %w", file, err)
	}
	created := os.IsNotExist(err)

	perm := os.FileMode(0o644)
	if created {
		if mode != 0 {
			perm = mode
		}
	} else if st, serr := os.Stat(file); serr == nil {
		perm = st.Mode().Perm()
	}

	text := string(orig)
	var next string
	switch {
	case created:
		next = block + "\n"
	case strings.Contains(text, footer) && !strings.Contains(text, header):
		return fmt.Errorf("%s: footer sin header; no se modifica el archivo", file)
	default:
		hi := strings.Index(text, header)
		if hi < 0 {
			if strings.TrimSpace(text) == "" {
				next = block + "\n"
			} else {
				next = strings.TrimRight(text, "\n") + "\n" + block + "\n"
			}
			break
		}
		rest := text[hi+len(header):]
		fi := strings.Index(rest, footer)
		if fi < 0 {
			return fmt.Errorf("%s: bloque incompleto (header sin footer); no se modifica el archivo", file)
		}
		end := hi + len(header) + fi + len(footer)
		if text[hi:end] == block {
			emit(fmt.Sprintf("##log %s: bloque ya al día", file))
			return nil
		}
		next = text[:hi] + block + text[end:]
	}

	if err := writeFileAtomic(file, next, perm); err != nil {
		return err
	}
	if created {
		emit(fmt.Sprintf("##log %s: bloque creado", file))
	} else {
		emit(fmt.Sprintf("##log %s: bloque actualizado", file))
	}
	return nil
}

// ---- path-add

type pathAddSpec struct {
	Dir string `json:"dir"`
}

func checkPathAdd(sp pathAddSpec) error {
	return requiredField("dir", sp.Dir)
}

func runPathAdd(_ context.Context, sp pathAddSpec, sio *stepIO) error {
	dir := expandPath(sp.Dir)
	if err := requiredField("dir", dir); err != nil {
		return err
	}
	return pathAddStep(dir, sio.emit)
}

// ---- git-clone

type gitCloneSpec struct {
	URL            string `json:"url"`
	Dest           string `json:"dest"`
	Ref            string `json:"ref"`
	Depth          int    `json:"depth"`
	KnownHostsFile string `json:"knownHostsFile"`
}

func checkGitClone(sp gitCloneSpec) error {
	if err := requiredField("url", sp.URL); err != nil {
		return err
	}
	if err := requiredField("dest", sp.Dest); err != nil {
		return err
	}
	if sp.Depth < 0 {
		return errors.New("depth no puede ser negativo")
	}
	return nil
}

func runGitClone(ctx context.Context, sp gitCloneSpec, sio *stepIO) error {
	repoURL := expandVars(sp.URL)
	dest := expandPath(sp.Dest)
	if err := requiredField("url", repoURL); err != nil {
		return err
	}
	if err := requiredField("dest", dest); err != nil {
		return err
	}
	if _, err := os.Stat(filepath.Join(dest, ".git")); err == nil {
		// Ya esta clonado: solo se actualiza si el plan pide una ref.
		if strings.TrimSpace(expandVars(sp.Ref)) == "" {
			sio.emit(fmt.Sprintf("##log ya clonado: %s", dest))
			return nil
		}
		return gitUpdate(ctx, sio, dest, expandVars(sp.Ref))
	}

	env := append([]string{}, sio.env...)
	env = append(env, "GIT_TERMINAL_PROMPT=0") // nunca preguntar por credenciales
	ssh := "ssh -o BatchMode=yes"
	if kh := expandPath(sp.KnownHostsFile); kh != "" {
		if _, err := os.Stat(kh); err != nil {
			return fmt.Errorf("known_hosts inexistente: %s", kh)
		}
		// known_hosts pinnado: la verificacion de host key es obligatoria.
		ssh = fmt.Sprintf("ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=%s", strconv.Quote(kh))
	}
	env = append(env, "GIT_SSH_COMMAND="+ssh)

	args := []string{"clone"}
	if sp.Depth > 0 {
		args = append(args, "--depth", strconv.Itoa(sp.Depth))
	}
	if ref := strings.TrimSpace(expandVars(sp.Ref)); ref != "" {
		args = append(args, "--branch", ref)
	}
	args = append(args, "--", repoURL, dest)
	if err := os.MkdirAll(filepath.Dir(dest), 0o755); err != nil {
		return err
	}
	sio.emit("$ git " + strings.Join(args[1:], " "))
	return gitRun(ctx, sio, env, args...)
}

// gitUpdate actualiza un clon existente a la ref pedida (fetch + checkout).
func gitUpdate(ctx context.Context, sio *stepIO, dest, ref string) error {
	sio.emit(fmt.Sprintf("##log actualizando %s a %s", dest, ref))
	if err := gitRun(ctx, sio, nil, "-C", dest, "fetch", "--all", "--prune"); err != nil {
		return err
	}
	return gitRun(ctx, sio, nil, "-C", dest, "checkout", ref)
}

// gitRun arranca git con stdout+stderr al log del paso (sin shell). env nil
// hereda el entorno del paso.
func gitRun(ctx context.Context, sio *stepIO, env []string, args ...string) error {
	c := exec.Command("git", args...)
	if env != nil {
		c.Env = env
	}
	setProcAttr(c)
	lw := &lineWriter{emit: sio.emit}
	c.Stdout, c.Stderr = lw, lw
	err := sio.start(ctx, c)
	lw.flush()
	return err
}
