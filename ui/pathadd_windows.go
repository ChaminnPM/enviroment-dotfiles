//go:build windows

package main

import (
	"errors"
	"fmt"
	"os"
	"strings"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

// pathAddStep añade dir al PATH de usuario (HKCU\Environment\Path) y avisa
// a la sesión para que los procesos nuevos lo vean (WM_SETTINGCHANGE): sin
// ese aviso Explorer no recarga el entorno y el PATH no se nota hasta cerrar
// la sesión.
func pathAddStep(dir string, emit func(string)) error {
	if strings.TrimSpace(dir) == "" {
		return errors.New("dir vacío")
	}
	k, err := registry.OpenKey(registry.CURRENT_USER, "Environment",
		registry.QUERY_VALUE|registry.SET_VALUE)
	if err != nil {
		return fmt.Errorf("no se pudo abrir HKCU\\Environment: %w", err)
	}
	defer k.Close()

	cur, typ, err := k.GetStringValue("Path")
	if err != nil && !errors.Is(err, registry.ErrNotExist) {
		return fmt.Errorf("no se pudo leer el Path de usuario: %w", err)
	}
	for _, entry := range strings.Split(cur, ";") {
		if strings.EqualFold(strings.TrimSpace(entry), dir) {
			addProcessPath(dir)
			emit(fmt.Sprintf("##log Path de usuario ya incluía %s", dir))
			return nil
		}
	}
	merged := dir
	if s := strings.TrimRight(cur, ";"); s != "" {
		merged = s + ";" + dir
	}
	// Se conserva el tipo original: REG_EXPAND_SZ si lo era, no degradarlo
	// a REG_SZ (romperia %USERPROFILE% y similares en el PATH).
	if typ == registry.EXPAND_SZ {
		err = k.SetExpandStringValue("Path", merged)
	} else {
		err = k.SetStringValue("Path", merged)
	}
	if err != nil {
		return fmt.Errorf("no se pudo escribir el Path de usuario: %w", err)
	}
	broadcastEnvChange()
	addProcessPath(dir)
	emit(fmt.Sprintf("##log Path de usuario += %s", dir))
	return nil
}

func addProcessPath(dir string) {
	for _, entry := range strings.Split(os.Getenv("PATH"), ";") {
		if strings.EqualFold(strings.TrimSpace(entry), dir) {
			return
		}
	}
	path := os.Getenv("PATH")
	if path == "" {
		_ = os.Setenv("PATH", dir)
	} else {
		_ = os.Setenv("PATH", dir+";"+path)
	}
}

// broadcastEnvChange publica WM_SETTINGCHANGE a todos los oyentes de la
// sesión. SendMessageTimeoutW (5s, abortar si cuelgan) para no bloquear nui
// si algún proceso no responde.
func broadcastEnvChange() {
	const (
		hwndBroadcast   = 0xffff
		wmSettingChange = 0x001A
		smtoAbortIfHung = 0x0002
	)
	name, err := windows.UTF16PtrFromString("Environment")
	if err != nil {
		return
	}
	proc := windows.NewLazySystemDLL("user32.dll").NewProc("SendMessageTimeoutW")
	proc.Call(uintptr(hwndBroadcast), uintptr(wmSettingChange), 0,
		uintptr(unsafe.Pointer(name)), smtoAbortIfHung, 5000, 0)
}
