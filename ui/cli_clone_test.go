package main

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestParseNuiStepResult(t *testing.T) {
	got, err := parseNuiStepResult("clonar='true'\nrepos='Centerware/cw-api\nCommon/telephony'\nnota='it'\\''s ok'\nvacio=''\n")
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]string{
		"clonar": "true",
		"repos":  "Centerware/cw-api\nCommon/telephony",
		"nota":   "it's ok",
		"vacio":  "",
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("parseNuiStepResult = %#v, esperado %#v", got, want)
	}
}

func TestParseNuiStepResultRejectsMalformedInput(t *testing.T) {
	for _, input := range []string{"repos=unquoted\n", "bad-key='x'\n", "repos='unterminated"} {
		if _, err := parseNuiStepResult(input); err == nil {
			t.Errorf("aceptó entrada inválida %q", input)
		}
	}
}

func TestReadRepoChoicesAndFolders(t *testing.T) {
	config := filepath.Join(t.TempDir(), "repos.txt")
	contents := "# Centerware -> ~/Nuxiba/Centerware\ncw-api\n# Reminder projects\nreminder-tool\n# Common\ntelephony\n"
	if err := os.WriteFile(config, []byte(contents), 0o600); err != nil {
		t.Fatal(err)
	}
	choices, err := readRepoChoices(config)
	if err != nil {
		t.Fatal(err)
	}
	if len(choices) != 3 || choices[0] != (repoChoice{group: "Centerware", name: "cw-api"}) || choices[1] != (repoChoice{group: "Reminder", name: "reminder-tool"}) {
		t.Fatalf("choices inesperadas: %#v", choices)
	}
	base := t.TempDir()
	if got := repoFolder(base, choices[0]); got != filepath.Join(base, "Centerware") {
		t.Errorf("repoFolder Centerware = %q", got)
	}
	if got := repoFolder(base, choices[1]); got != filepath.Join(base, "Slingshot") {
		t.Errorf("repoFolder Reminder = %q", got)
	}
	if got := repoFolder(base, choices[2]); got != filepath.Join(base, "Common") {
		t.Errorf("repoFolder Common = %q", got)
	}
}

func TestValidateSelectedOnlyAcceptsConfiguredChoices(t *testing.T) {
	choices := []repoChoice{{group: "Common", name: "one"}}
	got := validateSelected(choices, "Common/one\nCommon/../../outside\n")
	if !reflect.DeepEqual(got.entries, []string{"Common/one"}) {
		t.Fatalf("selección no validada: %#v", got.entries)
	}
}
