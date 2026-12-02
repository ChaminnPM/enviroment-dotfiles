"""Tests del launcher install.py (modo archivo vs stdin)."""

from __future__ import annotations

import argparse
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import install  # noqa: E402


class ScriptRootTests(unittest.TestCase):
    def test_stdin_no_es_un_checkout(self):
        # CPython define __file__ = "<stdin>" al leer el script por stdin; en
        # Windows esa ruta es invalida (WinError 123).
        with mock.patch.object(install, "__file__", "<stdin>", create=True):
            self.assertIsNone(install._script_root())

    def test_archivo_devuelve_su_directorio(self):
        with mock.patch.object(install, "__file__", str(ROOT / "install.py")):
            self.assertEqual(install._script_root(), ROOT)

    def test_ruta_invalida_no_revienta(self):
        with mock.patch.object(install, "__file__", "bad\x00name"), mock.patch.object(
            install.Path, "resolve", side_effect=OSError("ruta invalida")
        ):
            self.assertIsNone(install._script_root())


class PrepareRepoTests(unittest.TestCase):
    def args(self):
        return argparse.Namespace(repo_dir=None, repo_url="https://example.invalid/repo.git", ref="main")

    def test_reutiliza_src_actualizando_con_pull(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            (src / ".git").mkdir(parents=True)
            (src / "plan.json").write_text("{}", encoding="utf-8")
            with (
                mock.patch.object(install, "_script_root", return_value=None),
                mock.patch.object(install, "project_dir", return_value=Path(tmp)),
                mock.patch.object(install.shutil, "which", return_value="/usr/bin/git"),
                mock.patch.object(install.subprocess, "run", return_value=mock.Mock(returncode=0)) as run,
            ):
                self.assertEqual(install.prepare_repo(self.args()), src)
            argv = run.call_args[0][0]
            self.assertEqual(argv[:2], ["git", "-C"])
            self.assertIn("pull", argv)

    def test_sin_git_en_src_no_lanza_pull(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            (src / "plan.json").write_text("{}", encoding="utf-8")
            with (
                mock.patch.object(install, "_script_root", return_value=None),
                mock.patch.object(install, "project_dir", return_value=Path(tmp)),
                mock.patch.object(install.subprocess, "run") as run,
            ):
                self.assertEqual(install.prepare_repo(self.args()), src)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()