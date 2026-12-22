import os
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", "./data")).resolve()
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'analisei.db'}")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
TASK_MODE = os.getenv("TASK_MODE", "celery")
OCR_LANG = os.getenv("OCR_LANG", "por")
MAX_FILE_BYTES = int(os.getenv("MAX_FILE_MB", "50")) * 1024 * 1024
MAX_PAGES = int(os.getenv("MAX_PAGES", "1000"))
SEI_CACHE_BYTES = max(1, min(500, int(os.getenv("SEI_CACHE_MB", "25")))) * 1024 * 1024
SEI_CACHE_HOURS = max(1, min(168, int(os.getenv("SEI_CACHE_HOURS", "24"))))
DATA_DIR.mkdir(parents=True, exist_ok=True)
(DATA_DIR / "originals").mkdir(exist_ok=True)
(DATA_DIR / "tmp").mkdir(exist_ok=True)
# Pause between text documents read automatically after each listing query (seconds).
SEI_TEXT_PAUSE = max(0.0, min(5.0, float(os.getenv("SEI_TEXT_PAUSE", "0.3"))))
# Keep every SEI text of the listing offline right after each query (requested by the user).
SEI_AUTO_TEXTS = os.getenv("SEI_AUTO_TEXTS", "1") != "0"
# Set by iniciar.ps1: folder with the pointer to the data folder and a pending move request.
ANALISEI_HOME = os.getenv("ANALISEI_HOME", "")
