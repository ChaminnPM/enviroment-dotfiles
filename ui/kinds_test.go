package main

// Tests de los kinds nativos (schema 2), del contrato de schema y de
// `nui install`. Sin red: download usa httptest y git-clone un repo local.

import (
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

// ---------------------------------------------------------------- ayuda

// testLog recoge lo que emite un paso (mismo canal que el panel/log).
type testLog struct {
	mu    sync.Mutex
	lines []string
}

func (l *testLog) add(line string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.lines = append(l.lines, line)
}

func (l *testLog) text() string {
	l.mu.Lock()
	defer l.mu.Unlock()
	return strings.Join(l.lines, "\n")
}

// execKind decodifica, valida y ejecuta un kind tal como hace nui.
func execKind(t *testing.T, kind, spec string) (*testLog, error) {
	t.Helper()
	k, ok := kinds[kind]
	if !ok {
		t.Fatalf("kind desconocido en el registro: %s", kind)
	}
	raw := json.RawMessage(spec)
	if err := k.check(raw); err != nil {
		t.Fatalf("parámetros inválidos para %s: %v", kind, err)
	}
	lg := &testLog{}
	sio := &stepIO{ctx: context.Background(), env: os.Environ(), emit: lg.add}
	return lg, k.run(context.Background(), raw, sio)
}

// loadPlanJSON escribe el plan en un temp y lo carga (validación incluida).
func loadPlanJSON(t *testing.T, doc string) (plan, error) {
	t.Helper()
	p := filepath.Join(t.TempDir(), "plan.json")
	if err := os.WriteFile(p, []byte(doc), 0o600); err != nil {
		t.Fatal(err)
	}
	return loadPlan(p)
}

// TestHelperProcess es el subproceso de los tests del kind "run": se invoca
// re-ejecutando el binario de test con NUI_HELPER definido, para no depender
// de bins del sistema ni de un shell.
func TestHelperProcess(t *testing.T) {
	switch os.Getenv("NUI_HELPER") {
	case "":
		return // ejecucion normal de la suite
	case "out":
		fmt.Println("hola-mundo")
		os.Exit(0)
	case "fail":
		fmt.Fprintln(os.Stderr, "algo falló")
		os.Exit(3)
	case "sleep":
		time.Sleep(30 * time.Second)
	case "cwd":
		wd, _ := os.Getwd()
		fmt.Println(wd)
		os.Exit(0)
	}
	os.Exit(0)
}

// helperArgv es el argv de `run` que apunta al binario de test en modo.
func helperArgv(mode string) string {
	bin := os.Args[0]
	if abs, err := filepath.Abs(bin); err == nil {
		bin = abs // c.Dir del paso cambia el directorio de trabajo
	}
	return fmt.Sprintf(`{"argv":[%q,"-test.run=TestHelperProcess"],"env":{"NUI_HELPER":%q}}`,
		bin, mode)
}

// ------------------------------------------------------------- require-cmd

func TestKindRequireCmd(t *testing.T) {
	lg, err := execKind(t, "require-cmd", `{"names":["sh"]}`)
	if err != nil {
		t.Fatalf("comando presente rechazado: %v", err)
	}
	if !strings.Contains(lg.text(), "sh ->") {
		t.Fatalf("sin la ruta del comando: %s", lg.text())
	}

	_, err = execKind(t, "require-cmd", `{"names":["nui-comando-inexistente-xyz"]}`)
	if err == nil || !strings.Contains(err.Error(), "nui-comando-inexistente-xyz") {
		t.Fatalf("falta el comando y no se avisa: %v", err)
	}

	// La validación falla al cargar el plan, no en ejecución.
	if _, err := loadPlanJSON(t, `{"steps":[{"title":"x","schema":2,"kind":"require-cmd"}]}`); err == nil {
		t.Fatal("require-cmd sin names aceptado")
	}
}

// --------------------------------------------------------------------- run

func TestKindRunStdoutAndEnv(t *testing.T) {
	lg, err := execKind(t, "run", helperArgv("out"))
	if err != nil {
		t.Fatalf("run falló: %v", err)
	}
	if !strings.Contains(lg.text(), "hola-mundo") {
		t.Fatalf("stdout no llego al log: %s", lg.text())
	}
}

func TestKindRunCwd(t *testing.T) {
	dir := t.TempDir()
	bin, err := filepath.Abs(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	spec := fmt.Sprintf(`{"argv":[%q,"-test.run=TestHelperProcess"],"cwd":%q,"env":{"NUI_HELPER":"cwd"}}`,
		bin, dir)
	lg, err := execKind(t, "run", spec)
	if err != nil {
		t.Fatalf("run falló: %v", err)
	}
	if !strings.Contains(lg.text(), dir) {
		t.Fatalf("cwd no aplicado, esperaba %q en: %s", dir, lg.text())
	}
}

func TestKindRunExitCode(t *testing.T) {
	_, err := execKind(t, "run", helperArgv("fail"))
	if err == nil {
		t.Fatal("exit 3 no devolvió error")
	}
	ee, ok := err.(*exec.ExitError)
	if !ok || ee.ExitCode() != 3 {
		t.Fatalf("error = %v, quiere exit 3", err)
	}
}

func TestKindRunTimeout(t *testing.T) {
	bin, err := filepath.Abs(os.Args[0])
	if err != nil {
		t.Fatal(err)
	}
	spec := fmt.Sprintf(`{"argv":[%q,"-test.run=TestHelperProcess"],"timeoutSec":1,"env":{"NUI_HELPER":"sleep"}}`,
		bin)
	start := time.Now()
	_, err = execKind(t, "run", spec)
	if err == nil || !strings.Contains(err.Error(), "timeout tras 1s") {
		t.Fatalf("sin timeout claro: %v", err)
	}
	if time.Since(start) > 10*time.Second {
		t.Fatalf("el timeout no corto el proceso: %s", time.Since(start))
	}
}

func TestKindRunValidate(t *testing.T) {
	if _, err := loadPlanJSON(t, `{"steps":[{"title":"x","schema":2,"kind":"run"}]}`); err == nil {
		t.Fatal("run sin argv aceptado")
	}
	if _, err := loadPlanJSON(t, `{"steps":[{"title":"x","schema":2,"kind":"run","argv":[]}]}`); err == nil {
		t.Fatal("run con argv vacío aceptado")
	}
}

// -------------------------------------------------------------------- copy

func TestKindCopyFileWithModeAndBackup(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "src.txt")
	dst := filepath.Join(dir, "dst.txt")
	if err := os.WriteFile(src, []byte("contenido nuevo"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(dst, []byte("contenido viejo"), 0o644); err != nil {
		t.Fatal(err)
	}

	spec := fmt.Sprintf(`{"src":%q,"dst":%q,"backup":true,"mode":"0600"}`, src, dst)
	if _, err := execKind(t, "copy", spec); err != nil {
		t.Fatalf("copy falló: %v", err)
	}
	got, err := os.ReadFile(dst)
	if err != nil || string(got) != "contenido nuevo" {
		t.Fatalf("dst = %q, %v", got, err)
	}
	if st, err := os.Stat(dst); err != nil || st.Mode().Perm() != 0o600 {
		t.Fatalf("permiso dst = %v, %v (quiere 0600)", st.Mode().Perm(), err)
	}
	backs, err := filepath.Glob(dst + ".*")
	if err != nil || len(backs) != 1 {
		t.Fatalf("respaldos = %v, %v (quiere 1)", backs, err)
	}
	old, err := os.ReadFile(backs[0])
	if err != nil || string(old) != "contenido viejo" {
		t.Fatalf("respaldo = %q, %v", old, err)
	}
}

func TestKindCopyTreeDelete(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "src")
	dst := filepath.Join(dir, "dst")
	writeFile(t, filepath.Join(src, "a.txt"), "a")
	writeFile(t, filepath.Join(src, "sub", "b.txt"), "b")
	writeFile(t, filepath.Join(dst, "stale.txt", "x"), "sobrante")

	spec := fmt.Sprintf(`{"src":%q,"dst":%q,"delete":true}`, src, dst)
	if _, err := execKind(t, "copy", spec); err != nil {
		t.Fatalf("copy falló: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dst, "sub", "b.txt")); err != nil {
		t.Fatalf("árbol no copiado: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dst, "stale.txt")); !os.IsNotExist(err) {
		t.Fatal("delete no borró lo que no viene del origen")
	}
	// Sin delete, lo que ya estaba en dst se conserva.
	dst2 := filepath.Join(dir, "dst2")
	writeFile(t, filepath.Join(dst2, "keep.txt"), "k")
	if _, err := execKind(t, "copy", fmt.Sprintf(`{"src":%q,"dst":%q}`, src, dst2)); err != nil {
		t.Fatalf("copy falló: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dst2, "keep.txt")); err != nil {
		t.Fatalf("sin delete se borro el archivo existente: %v", err)
	}
}

func TestKindCopyMissingSource(t *testing.T) {
	dir := t.TempDir()
	_, err := execKind(t, "copy", fmt.Sprintf(`{"src":%q,"dst":%q}`, filepath.Join(dir, "no"), filepath.Join(dir, "d")))
	if err == nil || !strings.Contains(err.Error(), "origen inexistente") {
		t.Fatalf("origen inexistente no detectado: %v", err)
	}
}

// --------------------------------------------------------------- download

func TestKindDownloadChecksumAndRetry(t *testing.T) {
	payload := []byte("archivo descargado")
	sum := sha256.Sum256(payload)
	sha := hex.EncodeToString(sum[:])
	dir := t.TempDir()

	var fails int
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/flaky.bin" && fails < 1 {
			fails++
			w.WriteHeader(http.StatusInternalServerError)
			return
		}
		_, _ = w.Write(payload)
	}))
	defer srv.Close()

	dst := filepath.Join(dir, "ok.bin")
	spec := fmt.Sprintf(`{"url":%q,"sha256":%q,"dst":%q}`, srv.URL+"/a.bin", sha, dst)
	lg, err := execKind(t, "download", spec)
	if err != nil {
		t.Fatalf("download falló: %v", err)
	}
	got, err := os.ReadFile(dst)
	if err != nil || string(got) != string(payload) {
		t.Fatalf("dst = %q, %v", got, err)
	}
	if !strings.Contains(lg.text(), "sha256 ok") {
		t.Fatalf("sin confirmación de checksum: %s", lg.text())
	}

	// Checksum malo: error claro y no se deja el archivo.
	bad := filepath.Join(dir, "bad.bin")
	spec = fmt.Sprintf(`{"url":%q,"sha256":%q,"dst":%q}`, srv.URL+"/a.bin", strings.Repeat("0", 64), bad)
	if _, err := execKind(t, "download", spec); err == nil || !strings.Contains(err.Error(), "checksum") {
		t.Fatalf("checksum incorrecto no detectado: %v", err)
	}
	if _, err := os.Stat(bad); !os.IsNotExist(err) {
		t.Fatal("queda un archivo con checksum incorrecto")
	}

	// Un 500 se reintenta y la segunda vale.
	dst2 := filepath.Join(dir, "flaky.bin")
	spec = fmt.Sprintf(`{"url":%q,"dst":%q}`, srv.URL+"/flaky.bin", dst2)
	lg, err = execKind(t, "download", spec)
	if err != nil {
		t.Fatalf("reintento falló: %v", err)
	}
	if !strings.Contains(lg.text(), "reintento") {
		t.Fatalf("no se registro el reintento: %s", lg.text())
	}
	if _, err := os.Stat(dst2); err != nil {
		t.Fatalf("dst tras reintento: %v", err)
	}
}

func TestKindDownloadValidate(t *testing.T) {
	if _, err := loadPlanJSON(t, `{"steps":[{"title":"x","schema":2,"kind":"download","url":"ftp://x/y"}]}`); err == nil {
		t.Fatal("url no http aceptada en la validación")
	}
	if _, err := loadPlanJSON(t, `{"steps":[{"title":"x","schema":2,"kind":"download","url":"http://x/y","sha256":"abc"}]}`); err == nil {
		t.Fatal("sha256 de longitud incorrecta aceptado")
	}
}

// ------------------------------------------------------------- extract-gz

func TestKindExtractGz(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "f.gz")
	dst := filepath.Join(dir, "out", "f.txt")
	payload := []byte("linea uno\nlinea dos\n")

	f, err := os.Create(src)
	if err != nil {
		t.Fatal(err)
	}
	zw := gzip.NewWriter(f)
	if _, err := zw.Write(payload); err != nil {
		t.Fatal(err)
	}
	zw.Close()
	f.Close()

	spec := fmt.Sprintf(`{"src":%q,"dst":%q,"mode":"0640"}`, src, dst)
	if _, err := execKind(t, "extract-gz", spec); err != nil {
		t.Fatalf("extract falló: %v", err)
	}
	got, err := os.ReadFile(dst)
	if err != nil || string(got) != string(payload) {
		t.Fatalf("dst = %q, %v", got, err)
	}
	if st, err := os.Stat(dst); err != nil || st.Mode().Perm() != 0o640 {
		t.Fatalf("permiso = %v, %v (quiere 0640)", st.Mode().Perm(), err)
	}

	// Un archivo que no es gzip falla claro.
	bad := filepath.Join(dir, "bad.gz")
	if err := os.WriteFile(bad, []byte("no es gzip"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := execKind(t, "extract-gz", fmt.Sprintf(`{"src":%q,"dst":%q}`, bad, dst)); err == nil {
		t.Fatal("un archivo sin gzip aceptado")
	}
}

// ------------------------------------------------------------------ mkdir

func TestKindMkdir(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "a", "b")
	spec := fmt.Sprintf(`{"path":%q}`, path)
	if _, err := execKind(t, "mkdir", spec); err != nil {
		t.Fatalf("mkdir falló: %v", err)
	}
	if st, err := os.Stat(path); err != nil || !st.IsDir() {
		t.Fatalf("directorio no creado: %v", err)
	}
	// Segunda ejecución: idempotente.
	if _, err := execKind(t, "mkdir", spec); err != nil {
		t.Fatalf("mkdir repetido falló: %v", err)
	}
	// Un archivo en la ruta es un error claro.
	file := filepath.Join(dir, "archivo")
	if err := os.WriteFile(file, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := execKind(t, "mkdir", fmt.Sprintf(`{"path":%q}`, file)); err == nil {
		t.Fatal("mkdir sobre un archivo aceptado")
	}
}

// ---------------------------------------------------------- managed-block

func managedSpec(file, content string) string {
	return fmt.Sprintf(`{"file":%q,"header":"# >>> t >>>","footer":"# <<< t <<<","content":%q}`,
		file, content)
}

func TestKindManagedBlockIdempotent(t *testing.T) {
	dir := t.TempDir()
	file := filepath.Join(dir, "rc.txt")
	if err := os.WriteFile(file, []byte("previo\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(file, 0o600); err != nil {
		t.Fatal(err)
	}

	if _, err := execKind(t, "managed-block", managedSpec(file, "linea=1")); err != nil {
		t.Fatalf("primer bloque falló: %v", err)
	}
	first, err := os.ReadFile(file)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(first), "previo\n# >>> t >>>") {
		t.Fatalf("bloque no insertado tras lo existente:\n%s", first)
	}
	if st, _ := os.Stat(file); st.Mode().Perm() != 0o600 {
		t.Fatalf("permisos perdidos: %v", st.Mode().Perm())
	}

	// Segunda ejecución: ni duplica ni reescribe.
	if _, err := execKind(t, "managed-block", managedSpec(file, "linea=1")); err != nil {
		t.Fatalf("segunda ejecución falló: %v", err)
	}
	second, _ := os.ReadFile(file)
	if string(first) != string(second) {
		t.Fatalf("el bloque cambio en la segunda ejecución:\n%s\n---\n%s", first, second)
	}
	if c := strings.Count(string(second), "# >>> t >>>"); c != 1 {
		t.Fatalf("header duplicado (%d veces)", c)
	}

	// Contenido nuevo: se sustituye el bloque, sigue con una sola copia.
	if _, err := execKind(t, "managed-block", managedSpec(file, "linea=2")); err != nil {
		t.Fatalf("actualización falló: %v", err)
	}
	third, _ := os.ReadFile(file)
	if !strings.Contains(string(third), "linea=2") || strings.Contains(string(third), "linea=1") {
		t.Fatalf("bloque no actualizado:\n%s", third)
	}
	if c := strings.Count(string(third), "# >>> t >>>"); c != 1 {
		t.Fatalf("header duplicado tras actualizar (%d veces)", c)
	}
}

func TestKindManagedBlockIncompleteFails(t *testing.T) {
	dir := t.TempDir()
	file := filepath.Join(dir, "rc.txt")
	original := "previo\n# >>> t >>>\nsolo el header\n"
	if err := os.WriteFile(file, []byte(original), 0o600); err != nil {
		t.Fatal(err)
	}

	_, err := execKind(t, "managed-block", managedSpec(file, "linea=1"))
	if err == nil || !strings.Contains(err.Error(), "header sin footer") {
		t.Fatalf("bloque incompleto no detectado: %v", err)
	}
	now, _ := os.ReadFile(file)
	if string(now) != original {
		t.Fatalf("el archivo se toco a pesar del error:\n%s", now)
	}
}

// --------------------------------------------------------------- path-add

func TestKindPathAddProfile(t *testing.T) {
	home := t.TempDir()
	t.Setenv("HOME", home)
	profile := filepath.Join(home, ".profile")
	if err := os.WriteFile(profile, []byte("# mi profile\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	bin := filepath.Join(home, ".local", "bin")
	if _, err := execKind(t, "path-add", fmt.Sprintf(`{"dir":%q}`, bin)); err != nil {
		t.Fatalf("path-add falló: %v", err)
	}
	first, err := os.ReadFile(profile)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(first), "# mi profile") {
		t.Fatalf("se perdio el contenido original:\n%s", first)
	}
	if !strings.Contains(string(first), `export PATH="`+bin+`:$PATH"`) {
		t.Fatalf("linea PATH ausente:\n%s", first)
	}
	if !strings.Contains(string(first), pathHeader) {
		t.Fatalf("sin marcas del bloque gestionado:\n%s", first)
	}

	// Segunda ejecución: no duplica.
	if _, err := execKind(t, "path-add", fmt.Sprintf(`{"dir":%q}`, bin)); err != nil {
		t.Fatalf("path-add repetido falló: %v", err)
	}
	second, _ := os.ReadFile(profile)
	if string(first) != string(second) {
		t.Fatalf("el profile cambió en la segunda ejecución:\n%s\n---\n%s", first, second)
	}
	if c := strings.Count(string(second), pathHeader); c != 1 {
		t.Fatalf("bloque duplicado (%d veces)", c)
	}
}

// ------------------------------------------------------------- git-clone

func TestKindGitClone(t *testing.T) {
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git no disponible")
	}
	dir := t.TempDir()
	src := filepath.Join(dir, "src")
	bare := filepath.Join(dir, "bare.git")
	dest := filepath.Join(dir, "dest")

	gitIn(t, "", "-c", "init.defaultBranch=main", "init", src)
	writeFile(t, filepath.Join(src, "hola.txt"), "hola\n")
	gitIn(t, src, "add", ".")
	gitIn(t, src, "-c", "user.email=t@test", "-c", "user.name=t", "commit", "-m", "inicial")
	gitIn(t, "", "clone", "--bare", src, bare)

	spec := fmt.Sprintf(`{"url":%q,"dest":%q}`, bare, dest)
	if _, err := execKind(t, "git-clone", spec); err != nil {
		t.Fatalf("clone falló: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dest, "hola.txt")); err != nil {
		t.Fatalf("archivo no clonado: %v", err)
	}

	// Segunda ejecución sin ref: ya clonado, sin error ni red.
	lg, err := execKind(t, "git-clone", spec)
	if err != nil {
		t.Fatalf("clone repetido falló: %v", err)
	}
	if !strings.Contains(lg.text(), "ya clonado") {
		t.Fatalf("sin aviso de ya clonado: %s", lg.text())
	}

	// Con ref existente: fetch + checkout sobre el clon ya creado.
	specRef := fmt.Sprintf(`{"url":%q,"dest":%q,"ref":"main"}`, bare, dest)
	if _, err := execKind(t, "git-clone", specRef); err != nil {
		t.Fatalf("update falló: %v", err)
	}

	// known_hosts inexistente: error claro antes de clonar.
	specKH := fmt.Sprintf(`{"url":%q,"dest":%q,"knownHostsFile":%q}`, bare, filepath.Join(dir, "d2"),
		filepath.Join(dir, "known_hosts"))
	if _, err := execKind(t, "git-clone", specKH); err == nil || !strings.Contains(err.Error(), "known_hosts") {
		t.Fatalf("known_hosts inexistente no detectado: %v", err)
	}
}

// gitIn ejecuta git y falla el test si devuelve error.
func gitIn(t *testing.T, dir string, args ...string) string {
	t.Helper()
	c := exec.Command("git", args...)
	if dir != "" {
		c.Dir = dir
	}
	out, err := c.CombinedOutput()
	if err != nil {
		t.Fatalf("git %s: %v\n%s", strings.Join(args, " "), err, out)
	}
	return strings.TrimSpace(string(out))
}

// ------------------------------------------------- contrato del schema v2

func TestSchemaV2Validation(t *testing.T) {
	cases := []struct {
		name string
		doc  string
		want string // substring del error; vacio = debe cargar bien
	}{
		{
			name: "schema legacy requiere migración",
			doc:  `{"steps":[{"title":"A","cmd":"true"}]}`,
			want: "schema no soportado",
		},
		{
			name: "schema 2 a nivel de plan",
			doc:  `{"schema":2,"steps":[{"title":"A","kind":"mkdir","path":"/tmp/x"}]}`,
		},
		{
			name: "schema 2 por paso",
			doc:  `{"steps":[{"title":"A","schema":2,"kind":"mkdir","path":"/tmp/x"}]}`,
		},
		{
			name: "plan schema 2 con cmd",
			doc:  `{"schema":2,"steps":[{"title":"A","cmd":"bash step.sh"}]}`,
			want: "no admite \"cmd\"",
		},
		{
			name: "plan schema 2 con kind y cmd",
			doc:  `{"schema":2,"steps":[{"title":"A","kind":"mkdir","path":"/x","cmd":"true"}]}`,
			want: "no admite \"cmd\"",
		},
		{
			name: "schema 2 sin kind",
			doc:  `{"schema":2,"steps":[{"title":"A"}]}`,
			want: "sin \"kind\"",
		},
		{
			name: "kind desconocido",
			doc:  `{"schema":2,"steps":[{"title":"A","kind":"teletransporte"}]}`,
			want: "kind desconocido",
		},
		{
			name: "kind sin parametros obligatorios",
			doc:  `{"schema":2,"steps":[{"title":"A","kind":"mkdir"}]}`,
			want: "path vacío",
		},
		{
			name: "schema 2 con interactive",
			doc:  `{"schema":2,"steps":[{"title":"A","kind":"mkdir","path":"/x","interactive":true}]}`,
			want: "interactive",
		},
		{
			name: "schema no soportado",
			doc:  `{"schema":3,"steps":[{"title":"A","cmd":"true"}]}`,
			want: "schema no soportado",
		},
		{
			name: "kind ausente",
			doc:  `{"schema":2,"steps":[{"title":"A"}]}`,
			want: "sin \"kind\"",
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			_, err := loadPlanJSON(t, tc.doc)
			if tc.want == "" {
				if err != nil {
					t.Fatalf("plan válido rechazado: %v", err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("error = %v, quiere que contenga %q", err, tc.want)
			}
		})
	}
}

func TestSchemaV2StepRawAndDescribe(t *testing.T) {
	p, err := loadPlanJSON(t, `{"schema":2,"steps":[
		{"title":"A","kind":"copy","src":"/a","dst":"/b"},
		{"title":"B","kind":"mkdir","path":"/c"}]}`)
	if err != nil {
		t.Fatal(err)
	}
	if !isNativeStep(p, 0) || !isNativeStep(p, 1) {
		t.Fatal("los pasos schema 2 no se ven como nativos")
	}
	if got := describeStep(p.Steps[0]); !strings.Contains(got, "src=/a") || !strings.Contains(got, "dst=/b") {
		t.Fatalf("describeStep(copy) = %q", got)
	}
	if _, err := loadPlanJSON(t, `{"steps":[{"title":"A","cmd":"bash x.sh"}]}`); err == nil {
		t.Fatal("se aceptó un plan legacy que ejecutaría shell")
	}
}

// ------------------------------------------------------- nui install

// captureStdout redirige stdout mientras fn corre y devuelve su salida.
func captureStdout(t *testing.T, fn func() int) (int, string) {
	t.Helper()
	old := os.Stdout
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	os.Stdout = w
	code := fn()
	os.Stdout = old
	w.Close()
	out, err := io.ReadAll(r)
	if err != nil {
		t.Fatal(err)
	}
	return code, string(out)
}

// installPlanJSON es un plan schema 2 de 4 kinds que escribe en dir.
func installPlanJSON(dir string) string {
	return fmt.Sprintf(`{
		"title": "INSTALACIÓN DE PRUEBA",
		"schema": 2,
		"steps": [
			{"title":"Crear directorio","kind":"mkdir","path":"%[1]s/sub"},
			{"title":"Copiar archivo","kind":"copy","src":"%[1]s/src.txt","dst":"%[1]s/sub/out.txt"},
			{"title":"Bloque gestionado","kind":"managed-block","file":"%[1]s/sub/rc.txt",
			 "header":"# >>> t >>>","footer":"# <<< t <<<","content":"linea=1"},
			{"title":"Requisitos","kind":"require-cmd","names":["sh"]}
		]
	}`, dir)
}

// clearInstallEnv anula los modos globales por si el entorno externo los
// trae puestos (NUI_DRY_RUN dejaria los tests de instalacion sin ejecutar).
func clearInstallEnv(t *testing.T) {
	t.Helper()
	t.Setenv("NUI_PLAIN", "")
	t.Setenv("NUI_NONINTERACTIVE", "")
	t.Setenv("NUI_DRY_RUN", "")
	t.Setenv("NUI_ONLY", "")
}

func TestInstallSchema2Integration(t *testing.T) {
	clearInstallEnv(t)
	dir := t.TempDir()
	src := filepath.Join(dir, "src.txt")
	if err := os.WriteFile(src, []byte("origen"), 0o644); err != nil {
		t.Fatal(err)
	}
	planPath := filepath.Join(dir, "plan.json")
	if err := os.WriteFile(planPath, []byte(installPlanJSON(dir)), 0o600); err != nil {
		t.Fatal(err)
	}

	code, out := captureStdout(t, func() int {
		return cmdInstall([]string{"--plan", planPath, "--plain", "--log-dir", t.TempDir()})
	})
	if code != 0 {
		t.Fatalf("install devolvio %d, sin errores esperados. Salida:\n%s", code, out)
	}
	for _, f := range []string{"sub/out.txt", "sub/rc.txt"} {
		if _, err := os.Stat(filepath.Join(dir, f)); err != nil {
			t.Fatalf("%s no escrito: %v", f, err)
		}
	}
	if b, _ := os.ReadFile(filepath.Join(dir, "sub", "out.txt")); string(b) != "origen" {
		t.Fatalf("out.txt = %q", b)
	}
	for _, want := range []string{"REPORTE FINAL", "Crear directorio", "Bloque gestionado", "4 ok"} {
		if !strings.Contains(out, want) {
			t.Fatalf("falta %q en la salida:\n%s", want, out)
		}
	}
}

func TestInstallRejectsLegacySchema1(t *testing.T) {
	clearInstallEnv(t)
	dir := t.TempDir()
	planPath := filepath.Join(dir, "plan.json")
	doc := `{"title":"LEGACY","steps":[{"title":"Echo","cmd":"echo legacy-ok"}]}`
	if err := os.WriteFile(planPath, []byte(doc), 0o600); err != nil {
		t.Fatal(err)
	}
	code, _ := captureStdout(t, func() int {
		return cmdInstall([]string{"--plan", planPath, "--plain", "--log-dir", t.TempDir()})
	})
	if code != 2 {
		t.Fatalf("install legacy devolvió %d; se esperaba rechazo", code)
	}
}

func TestInstallDryRunAndOnly(t *testing.T) {
	clearInstallEnv(t)
	dir := t.TempDir()
	planPath := filepath.Join(dir, "plan.json")
	if err := os.WriteFile(planPath, []byte(installPlanJSON(dir)), 0o600); err != nil {
		t.Fatal(err)
	}

	// Dry-run: imprime el plan y no toca nada.
	code, out := captureStdout(t, func() int {
		return cmdInstall([]string{"--plan", planPath, "--dry-run"})
	})
	if code != 0 || !strings.Contains(out, "DRY-RUN") || !strings.Contains(out, "mkdir path=") {
		t.Fatalf("dry-run inesperado (%d):\n%s", code, out)
	}
	if _, err := os.Stat(filepath.Join(dir, "sub")); !os.IsNotExist(err) {
		t.Fatal("dry-run creo el directorio")
	}

	// NUI_ONLY: solo el paso cuyo titulo contiene el texto.
	t.Setenv("NUI_ONLY", "Crear directorio")
	code, out = captureStdout(t, func() int {
		return cmdInstall([]string{"--plan", planPath, "--plain", "--log-dir", t.TempDir()})
	})
	if code != 0 {
		t.Fatalf("only devolvio %d:\n%s", code, out)
	}
	if _, err := os.Stat(filepath.Join(dir, "sub")); err != nil {
		t.Fatalf("el paso filtrado no se ejecuto: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dir, "sub", "out.txt")); !os.IsNotExist(err) {
		t.Fatal("se ejecuto un paso fuera del filtro NUI_ONLY")
	}
	if !strings.Contains(out, "Crear directorio") || strings.Contains(out, "Copiar archivo") {
		t.Fatalf("el filtro NUI_ONLY no dejo solo ese paso:\n%s", out)
	}
}

// writeFile crea un archivo con sus directorios (ayuda de tests).
func writeFile(t *testing.T, path, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
}
