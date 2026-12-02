"""Tests del bloque gitconfig generado (rutas y compatibilidad con git)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from dotfiles_lib import common, identity  # noqa: E402


class GitconfigBlockTests(unittest.TestCase):
    def block(self):
        homes = {"home": Path(r"C:\Users\NUXIBA")}
        account = identity.Account(
            "Nuxiba", "bitbucket", "Nuxiba", "n@example.com", "nuxiba", Path(r"C:\Users\NUXIBA\Nuxiba")
        )
        with mock.patch.object(identity, "PATHS", mock.Mock(**homes)):
            return identity._gitconfig_block(("github", "N", "e"), [account], True)

    def test_sin_barras_invertidas(self):
        # git config trata "\" como escape: "C:\Users" es un valor invalido.
        block = self.block()
        self.assertNotIn("\\", block)
        self.assertIn("path = C:/Users/NUXIBA/.gitconfig-personal", block)
        self.assertIn('gitdir:C:/Users/NUXIBA/Nuxiba/"', block)

    @unittest.skipUnless(shutil.which("git"), "git no disponible")
    def test_git_acepta_el_bloque(self):
        block = self.block()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".gitconfig").write_text(block + "\n", encoding="utf-8")
            target = home / "destino.tmp"
            target.write_text("", encoding="utf-8")
            env = {
                **os.environ,
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
            }
            # git lee el global incluso con --file: un bloque invalido rompe todo.
            done = subprocess.run(
                ["git", "config", "--file", str(target), "user.name", "Test"],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_git_roto_no_bloquea_el_perfil(self):
        # Un ~/.gitconfig invalido hace fallar git config incluso con --file;
        # el perfil se escribe igual para que el paso pueda reparar el bloque.
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / ".gitconfig-personal"
            with mock.patch.object(identity.common, "have", return_value=True), mock.patch.object(
                identity.common, "run", side_effect=RuntimeError("bad config line 3")
            ):
                identity._write_profile(profile, "N", "e@example.com")
            text = profile.read_text(encoding="utf-8")
            self.assertIn("name = N", text)
            self.assertIn("email = e@example.com", text)


class ConfirmPanelTests(unittest.TestCase):
    def answer(self, value):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "confirm-k1.env").write_text(f"confirm={value}\n", encoding="utf-8")
            with mock.patch.object(common, "PANEL", True), mock.patch.dict(
                os.environ, {"NUI_PANEL": "1", "NUI_STATE_DIR": tmp}
            ):
                return common.confirm("k1", "Probar?")

    def test_enter_confirma(self):
        self.assertTrue(self.answer("true"))

    def test_n_omite(self):
        self.assertFalse(self.answer("false"))

    def test_sin_panel_interactivo_no_bloquea(self):
        # Runner de texto o nui viejo: nadie puede responder, no se espera.
        with mock.patch.object(common, "PANEL", True):
            env = {k: v for k, v in os.environ.items() if k != "NUI_PANEL"}
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertFalse(common.confirm("k1", "Probar?"))


class RegisterPanelTests(unittest.TestCase):
    def test_registro_pregunta_por_cada_llave(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ssh = home / ".ssh"
            ssh.mkdir()
            (ssh / "id_ed25519_personal.pub").write_text("ssh-ed25519 AAAA test\n", encoding="utf-8")
            config = home / ".config" / "enviroment-dotfiles"
            config.mkdir(parents=True)
            accounts = config / "git-accounts.json"
            accounts.write_text(
                '{"personal": {"platform": "github", "name": "N", "email": "e"}, "accounts": []}',
                encoding="utf-8",
            )
            paths = mock.Mock(home=home, ssh_dir=ssh, accounts=accounts, config=config, repo=ROOT)
            with (
                mock.patch.object(identity, "PATHS", paths),
                mock.patch.object(identity.common, "PANEL", True),
                mock.patch.object(identity.common, "confirm", return_value=True) as ask,
                mock.patch.object(identity, "ssh_test", return_value=True) as probe,
                mock.patch.object(identity.common, "copy_clipboard", return_value=True),
                mock.patch.object(identity.common, "open_url", return_value=True),
            ):
                self.assertEqual(identity.register(), 0)
            ask.assert_called_once()
            probe.assert_called_once()


if __name__ == "__main__":
    unittest.main()