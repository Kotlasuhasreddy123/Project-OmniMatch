"""Setup checks use an isolated directory and mocked Docker; never change real settings."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import setup_local


class SetupTests(unittest.TestCase):
    def test_id_preflight_rejects_blank_and_examples(self):
        self.assertFalse(setup_local.configured_workos_ids('WORKOS_CLIENT_ID=\nWORKOS_ORGANIZATION_ID=\n'))
        self.assertFalse(setup_local.configured_workos_ids('WORKOS_CLIENT_ID=client_your_application_id\nWORKOS_ORGANIZATION_ID=org_your_organization_id\n'))
        self.assertTrue(setup_local.configured_workos_ids('WORKOS_CLIENT_ID="client_ABC123"\nWORKOS_ORGANIZATION_ID=org_DEF456 # public ID\n'))

    def test_start_stops_before_build_when_access_is_unconfigured(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'backend').mkdir()
            (root / 'backend/.env').write_text('APP_SECRET_KEY=safe\nWORKOS_CLIENT_ID=\nWORKOS_ORGANIZATION_ID=\n')
            with patch.object(setup_local, 'ROOT', root), patch.object(sys, 'argv', ['setup_local.py', '--start']), \
                 patch.object(setup_local.shutil, 'disk_usage', return_value=Mock(free=30 * 1024**3)), \
                 patch.object(setup_local.shutil, 'which', return_value='docker'), \
                 patch.object(setup_local.subprocess, 'run', return_value=Mock(returncode=0)) as run, \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(setup_local.main(), 1)
                self.assertIn('--allow-unconfigured-access', output.getvalue())
                self.assertFalse(any('build' in call.args[0] for call in run.call_args_list))

    def test_explicit_preview_override_allows_build_without_access(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'backend').mkdir()
            (root / 'backend/.env').write_text('APP_SECRET_KEY=safe\nWORKOS_CLIENT_ID=\nWORKOS_ORGANIZATION_ID=\n')
            with patch.object(setup_local, 'ROOT', root), patch.object(sys, 'argv', ['setup_local.py', '--start', '--allow-unconfigured-access']), \
                 patch.object(setup_local.shutil, 'disk_usage', return_value=Mock(free=30 * 1024**3)), \
                 patch.object(setup_local.shutil, 'which', return_value='docker'), \
                 patch.object(setup_local.subprocess, 'run', return_value=Mock(returncode=0)) as run, \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(setup_local.main(), 0)
                self.assertTrue(any('build' in call.args[0] for call in run.call_args_list))
                self.assertIn('Sign-in will remain unavailable', output.getvalue())

    def test_verification_uses_requested_frontend_address(self):
        health = io.BytesIO(b'{"qdrant_connected": true, "whisper_loaded": true}')
        frontend = io.BytesIO(b''); frontend.status = 200
        auth = io.BytesIO(b'{"configured": true}')
        with patch.object(sys, 'argv', ['setup_local.py', '--verify', '--frontend', 'http://localhost:3013/']), \
             patch.object(setup_local.urllib.request, 'urlopen', side_effect=[health, frontend, auth]) as urlopen, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(setup_local.main(), 0)
            self.assertEqual(urlopen.call_args_list[1].args[0], 'http://localhost:3013/preview/')
            self.assertIn('"frontend_auth_configuration_verified": false', output.getvalue())
            self.assertIn('does not verify the frontend', output.getvalue())

    def test_creates_distinct_secrets_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "backend").mkdir()
            (root / "backend/.env.example").write_text("APP_SECRET_KEY=change-me-to-a-random-256-bit-secret\nJWT_SECRET_KEY=change-me-to-another-random-256-bit-secret\n")
            with patch.object(setup_local, "ROOT", root), patch.object(sys, "argv", ["setup_local.py"]), patch.object(setup_local.shutil, "which", return_value="docker"), patch.object(setup_local.subprocess, "run", return_value=Mock(returncode=0)), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(setup_local.main(), 0)
                saved = (root / "backend/.env").read_text()
                values = [line.split("=", 1)[1] for line in saved.splitlines()]
                self.assertEqual(len(set(values)), 2)
                self.assertTrue(all(len(value) == 64 for value in values))
                self.assertEqual(setup_local.main(), 0)
                self.assertEqual((root / "backend/.env").read_text(), saved)

    def test_stops_without_docker_and_does_not_create_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(setup_local, "ROOT", root), patch.object(sys, "argv", ["setup_local.py"]), patch.object(setup_local.shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(setup_local.main(), 1)
                self.assertFalse((root / "backend/.env").exists())


class StoragePreflightTests(unittest.TestCase):
    def test_low_space_stops_before_any_docker_command(self):
        for arguments in [['setup_local.py', '--start'], ['setup_local.py', '--start', '--advanced']]:
            with self.subTest(arguments=arguments), patch('sys.argv', arguments), \
                 patch.object(setup_local.shutil, 'disk_usage', return_value=Mock(free=1024**3)), \
                 patch.object(setup_local.subprocess, 'run') as run, contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(setup_local.main(), 1)
                self.assertIn('Free at least', output.getvalue())
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
