import os
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from environment_config import load_backend_environment


class EnvironmentConfigTests(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

        self.env_file = Path(self.folder.name) / ".env"

        self.env_file.write_text(
            "GEMINI_API_KEY=synthetic_test_key\n",
            encoding="utf-8"
        )

    def test_automatic_loading(self):
        with patch.dict(os.environ, {}, clear=True):
            load_backend_environment(self.env_file)

            self.assertEqual(
                os.environ["GEMINI_API_KEY"],
                "synthetic_test_key"
            )

    def test_existing_environment_preserved(self):
        with patch.dict(os.environ, {
            "GEMINI_API_KEY": "existing_key"
        }, clear=True):

            load_backend_environment(self.env_file)

            self.assertEqual(
                os.environ["GEMINI_API_KEY"],
                "existing_key"
            )

    def test_offline_credentials_protected(self):
        with patch.dict(os.environ, {
            "CROPADVISOR_DISABLE_DOTENV": "1"
        }, clear=True):

            self.assertFalse(
                load_backend_environment(self.env_file)
            )

            self.assertNotIn(
                "GEMINI_API_KEY",
                os.environ
            )

    def test_missing_file(self):
        with patch.dict(os.environ, {}, clear=True):

            self.assertFalse(
                load_backend_environment(
                    Path(self.folder.name) / "missing.env"
                )
            )

    def test_application_wiring(self):
        with patch(
            "environment_config.load_backend_environment"
        ) as loader:

            import app

            loader.assert_called_once_with()


if __name__ == "__main__":
    unittest.main(verbosity=2)
