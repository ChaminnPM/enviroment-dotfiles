package main

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestLoadPlanDynamicRepoOptions(t *testing.T) {
	repo := t.TempDir()
	config := filepath.Join(repo, "config", "repos.txt")
	if err := os.MkdirAll(filepath.Dir(config), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(config, []byte("# Centerware\ncw-api\n# Common\nfreeswitch\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	planPath := filepath.Join(repo, "plan.json")
	planJSON := `{"schema":2,"steps":[{"title":"Repos","kind":"mkdir","path":"/tmp/nui-test","inputs":[{"type":"confirm","name":"clonar","default":"false"},{"type":"select","name":"repos","options_from":"$REPO_DIR/config/repos.txt","multi":true,"show_if":[{"field":"clonar","op":"eq","value":"true"}]}]}]}`
	if err := os.WriteFile(planPath, []byte(planJSON), 0o600); err != nil {
		t.Fatal(err)
	}
	old := os.Getenv("REPO_DIR")
	if err := os.Setenv("REPO_DIR", repo); err != nil {
		t.Fatal(err)
	}
	defer os.Setenv("REPO_DIR", old)

	got, err := loadPlan(planPath)
	if err != nil {
		t.Fatal(err)
	}
	want := []string{"Centerware/cw-api", "Common/freeswitch"}
	if !reflect.DeepEqual(got.Steps[0].Inputs[1].Options, want) {
		t.Fatalf("opciones = %v; esperadas %v", got.Steps[0].Inputs[1].Options, want)
	}
}
