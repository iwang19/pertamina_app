from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "sister_ptk.db"
APP_NAME = "SISTER-PTK"
APP_SUBTITLE = "Sistem Informasi Inventaris & Logistik Maritim — PT Pertamina Trans Kontinental"
PILOT_AREA = "Area Pilot Pelabuhan Tanjung Emas, Semarang"
SESSION_COOKIE_NAME = "sister_ptk_session"
SESSION_TTL_HOURS = 12
