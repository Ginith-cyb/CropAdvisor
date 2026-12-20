import os
from pathlib import Path
from dotenv import load_dotenv


def load_backend_environment(path=None):
    if os.environ.get("CROPADVISOR_DISABLE_DOTENV") == "1":
        return False

    env_path = (
        Path(path) if path is not None
        else Path(__file__).resolve().parent / ".env"
    )

    if not env_path.is_file():
        return False

    return load_dotenv(
        dotenv_path=env_path,
        override=False,
        interpolate=False
    )
