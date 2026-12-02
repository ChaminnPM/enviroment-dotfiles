"""Tests del launcher install.py (modo archivo vs stdin)."""

from __future__ import annotations

import sys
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


if __name__ == "__main__":
    unittest.main()
