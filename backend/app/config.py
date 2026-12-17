import os
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", "./data")).resolve()
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'analisei.db'}")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
TASK_MODE = os.getenv("TASK_MODE", "celery")
OCR_LANG = os.getenv("OCR_LANG", "por")
MAX_FILE_BYTES = int(os.getenv("MAX_FILE_MB", "50")) * 1024 * 1024
MAX_PAGES = int(os.getenv("MAX_PAGES", "1000"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
(DATA_DIR / "originals").mkdir(exist_ok=True)
(DATA_DIR / "tmp").mkdir(exist_ok=True)
