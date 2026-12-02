"""Tests del motor Python (sin red, con HOME aislado)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TEMP = tempfile.mkdtemp(prefix="dotfiles-tests-")
os.environ["DOTFILES_HOME"] = _TEMP
os.environ.pop("NUI_STEP_RESULT", None)
os.environ.pop("NUI_STATE_DIR", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from dotfiles_lib import common, identity, packages, sync, theme  # noqa: E402

sys.path.insert(0, str(common.PATHS.repo))
from install import _repo_slug as install_slug  # noqa: E402
from install import _script_root as install_script_root  # noqa: E402


class ThemeTests(unittest.TestCase):
    def test_render_replaces_known_tokens(self) -> None:
        tokens = {"THEME_BG": "#000000", "THEME_FG": "#ffffff"}
        self.assertEqual(theme.render_text("bg={{THEME_BG}} fg={{THEME_FG}}", tokens), "bg=#000000 fg=#ffffff")

    def test_render_keeps_unknown_tokens(self) -> None:
        self.assertEqual(theme.render_text("{{NO_EXISTE}}", {}), "{{NO_EXISTE}}")

    def test_load_has_defaults_and_file(self) -> None:
        tokens, path = theme.load("dracula")
        self.assertEqual(tokens["THEME_NAME"], "dracula")
        self.assertTrue(path.is_file())
        self.assertEqual(tokens["__file"], str(path))

    def test_invalid_theme_name_rejected(self) -> None:
        self.assertFalse(theme.valid_name("../etc/passwd"))
        self.assertFalse(theme.valid_name("no-existe"))

    def test_jsonc_strip_keeps_urls(self) -> None:
        text = '{\n // comentario\n "url": "https://x/y",\n /* bloque */\n "n": 1\n}'
        stripped = theme._jsonc_strip(text)
        self.assertIn("https://x/y", stripped)
        self.assertNotIn("comentario", stripped)
        import json

        self.assertEqual(json.loads(stripped), {"url": "https://x/y", "n": 1})

    def test_wt_scheme_never_returns_comments(self) -> None:
        tokens, _ = theme.load("dracula")
        scheme = theme._wt_scheme(tokens)
        self.assertTrue(scheme)
        self.assertFalse([key for key in scheme if key.startswith("$")])


class PathRefreshTests(unittest.TestCase):
    def test_refresh_session_path_adds_managed_dirs(self) -> None:
        bin_dir = Path(_TEMP) / "bin-refresh"
        bin_dir.mkdir(exist_ok=True)
        tool = bin_dir / "herramienta-test"
        tool.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        tool.chmod(0o755)
        common.env_path_add(bin_dir)
        os.environ["PATH"] = os.pathsep.join(
            part for part in os.environ.get("PATH", "").split(os.pathsep) if part != str(bin_dir)
        )
        common.refresh_session_path()
        self.assertIn(str(bin_dir), os.environ.get("PATH", "").split(os.pathsep))
        self.assertEqual(common.which("herramienta-test"), str(tool))


class ManagedBlockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(_TEMP) / "bloque.conf"
        self.path.write_text("contenido previo\n", encoding="utf-8")

    def test_append_is_idempotent(self) -> None:
        for _ in range(2):
            self.assertTrue(common.managed_block(self.path, "# >>> h", "# <<< f", "cuerpo"))
        text = self.path.read_text(encoding="utf-8")
        self.assertEqual(text.count("# >>> h"), 1)
        self.assertTrue(text.startswith("contenido previo\n"))
        self.assertIn("cuerpo", text)

    def test_prepend_goes_first(self) -> None:
        common.managed_block(self.path, "# >>> h", "# <<< f", "cuerpo", "prepend")
        self.assertTrue(self.path.read_text(encoding="utf-8").startswith("# >>> h\ncuerpo"))

    def test_incomplete_block_is_not_touched(self) -> None:
        self.path.write_text("# >>> h\nsin cierre\n", encoding="utf-8")
        self.assertFalse(common.managed_block(self.path, "# >>> h", "# <<< f", "cuerpo"))
        self.assertEqual(self.path.read_text(encoding="utf-8"), "# >>> h\nsin cierre\n")

    def test_block_body(self) -> None:
        common.managed_block(self.path, "# >>> h", "# <<< f", "linea")
        self.assertEqual(common.block_body(self.path, "# >>> h", "# <<< f"), "linea")


class ResultsTests(unittest.TestCase):
    def test_read_results_quotes_and_spaces(self) -> None:
        path = Path(_TEMP) / "result.env"
        path.write_text("p_name='Ana Maria'\nextras='bat\neza'\n", encoding="utf-8")
        os.environ["NUI_STEP_RESULT"] = str(path)
        try:
            values = common.read_results()
            self.assertEqual(values["p_name"], "Ana Maria")
            self.assertEqual(values["extras"], "bat\neza")
        finally:
            os.environ.pop("NUI_STEP_RESULT", None)


class IdentityTests(unittest.TestCase):
    def test_slugify_ascii(self) -> None:
        self.assertEqual(identity.slugify("Nuxiba Dev"), "nuxiba-dev")
        self.assertEqual(identity.slugify("Añejo_2"), "anejo_2")

    def test_control_characters_rejected(self) -> None:
        self.assertFalse(identity._valid("Nombre", "a\x00b"))
        self.assertFalse(identity._valid("Nombre", "a[b]"))
        self.assertTrue(identity._valid("Nombre", "Chaminn"))

    def test_profiles_routing(self) -> None:
        slug = identity.slugify("Demo")
        block = identity._instead_block(slug, "bitbucket")
        self.assertIn('git@git-demo:', block)
        self.assertIn("insteadOf = git@bitbucket.org:", block)
        self.assertNotIn("github", block)


class PackagesTests(unittest.TestCase):
    def test_fallback_specs_point_to_real_urls(self) -> None:
        for name, (binary, url, _inner) in packages.FALLBACKS.items():
            self.assertTrue(binary, name)
            self.assertTrue(url.startswith("https://"), name)

    def test_base_packages_only_lists_missing(self) -> None:
        self.assertIsInstance(packages._base_packages(), list)

    def test_windows_manifest_is_valid(self) -> None:
        manifest = common.read_json(common.PATHS.repo / "config" / "windows" / "packages.json")
        for section in ("base", "custom", "apps"):
            self.assertTrue(manifest.get(section), section)
            for entry in manifest[section]:
                self.assertIn("key", entry)


class SyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(_TEMP) / "sync"
        for child in ("src", "dst"):
            (self.root / child).mkdir(parents=True, exist_ok=True)
        (self.root / "src" / "a.env").write_text("a\n", encoding="utf-8")
        (self.root / "dst" / "a.env").write_text("viejo\n", encoding="utf-8")
        (self.root / "dst" / "sobra.env").write_text("x\n", encoding="utf-8")

    def tearDown(self) -> None:
        os.environ.pop("SYNC_DELETE", None)
        os.environ.pop("NUI_DRY_RUN", None)

    def test_mirror_without_delete_keeps_extras(self) -> None:
        sync._mirror(self.root / "src", self.root / "dst")
        self.assertEqual((self.root / "dst" / "a.env").read_text(encoding="utf-8"), "a\n")
        self.assertTrue((self.root / "dst" / "sobra.env").exists())

    def test_mirror_with_delete_removes_extras(self) -> None:
        os.environ["SYNC_DELETE"] = "1"
        sync._mirror(self.root / "src", self.root / "dst")
        self.assertFalse((self.root / "dst" / "sobra.env").exists())

    def test_sync_flags_become_env(self) -> None:
        import dotfiles

        with mock.patch.object(sync, "pull", return_value=0) as pull:
            self.assertEqual(dotfiles.cmd_sync(["--dry-run", "--delete", "pull"]), 0)
        pull.assert_called_once()
        self.assertEqual(os.environ["NUI_DRY_RUN"], "1")
        self.assertEqual(os.environ["SYNC_DELETE"], "1")


class ArchTests(unittest.TestCase):
    def test_machine_arch_maps_names(self) -> None:
        with mock.patch("platform.machine", return_value="AMD64"):
            self.assertEqual(common.machine_arch(), "x64")
        with mock.patch("platform.machine", return_value="aarch64"):
            self.assertEqual(common.machine_arch(), "arm64")
        with mock.patch("platform.machine", side_effect=AttributeError), mock.patch.dict(
            os.environ, {"PROCESSOR_ARCHITECTURE": "ARM64"}
        ):
            self.assertEqual(common.machine_arch(), "arm64")


class OpenCodeTests(unittest.TestCase):
    def test_latest_uses_metadata_package(self) -> None:
        import io

        payload = b'{"version":"2.4.3","metadata":{"package":"@opencode/cli"}}'
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(payload)):
            self.assertEqual(packages._opencode_latest(), ("2.4.3", "@opencode/cli"))

    def test_latest_falls_back_without_metadata(self) -> None:
        import io

        payload = b'{"version":"2.4.3"}'
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(payload)):
            self.assertEqual(packages._opencode_latest(), ("2.4.3", "@opencode/cli"))


class LauncherTests(unittest.TestCase):
    def test_platform_binary_per_os_and_arch(self) -> None:
        sys.path.insert(0, str(common.PATHS.repo))
        import install

        with mock.patch.object(os, "name", "nt"), mock.patch.object(install, "_machine", return_value="x86_64"):
            self.assertEqual(install.platform_binary(), "nui-windows-amd64.exe.gz")
        with mock.patch.object(install, "_machine", return_value="aarch64"), mock.patch.object(install.sys, "platform", "linux"):
            self.assertEqual(install.platform_binary(), "nui-linux-arm64.gz")

    def test_repo_slug_accepts_git_and_https(self) -> None:
        self.assertEqual(install_slug("https://github.com/ChaminnPM/enviroment-dotfiles.git"), "ChaminnPM/enviroment-dotfiles")
        self.assertEqual(install_slug("https://github.com/ChaminnPM/enviroment-dotfiles"), "ChaminnPM/enviroment-dotfiles")

    def test_script_root_is_checkout(self) -> None:
        self.assertEqual(install_script_root(), common.PATHS.repo.resolve())

    def test_checksum_rejects_mismatch(self) -> None:
        sys.path.insert(0, str(common.PATHS.repo))
        import install

        with tempfile.TemporaryDirectory(prefix="dotfiles-sum-") as tmp:
            target = Path(tmp) / "nui-x.gz"
            target.write_bytes(b"datos")
            sums = Path(tmp) / "SHA256SUMS"
            sums.write_text("0" * 64 + "  nui-x.gz\n", encoding="ascii")
            with self.assertRaises(RuntimeError):
                install.verify_checksum(target, sums)


class PlanTests(unittest.TestCase):
    def test_plan_is_schema_2_with_18_python_steps(self) -> None:
        plan = common.read_json(common.PATHS.repo / "plan.json")
        self.assertEqual(plan["schema"], 2)
        self.assertEqual(len(plan["steps"]), 18)
        for step in plan["steps"]:
            self.assertEqual(step["kind"], "run")
            self.assertEqual(step["argv"][1], "scripts/dotfiles.py")
            self.assertEqual(step["cwd"], "$REPO_DIR")

    def test_persistence_precedes_verification(self) -> None:
        titles = [step["title"] for step in common.read_json(common.PATHS.repo / "plan.json")["steps"]]
        self.assertLess(
            titles.index("Persistencia de entorno"), titles.index("Verificacion final")
        )

    def test_every_command_dispatches(self) -> None:
        import dotfiles

        plan = common.read_json(common.PATHS.repo / "plan.json")
        for step in plan["steps"]:
            self.assertIn(step["argv"][2], dotfiles.COMMANDS, step["title"])

    def test_shell_scripts_are_gone(self) -> None:
        offenders = [
            path
            for path in common.PATHS.repo.rglob("*")
            if path.is_file()
            and path.suffix in {".sh", ".ps1", ".psm1"}
            and ".git" not in path.parts
            and "config/opencode" not in path.as_posix()
        ]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
