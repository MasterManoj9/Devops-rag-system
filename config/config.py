import os
from pathlib import Path
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parent / "config.env"
load_dotenv(dotenv_path=ENV_PATH)

load_dotenv(ENV_PATH.with_name("phase7.env"))

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
