"""Settings, read from environment variables (or a local .env file next to README.md).

Local development uses the defaults below. In production (Render) set:
  INLET_DATABASE_URL  mysql://user:password@host:port/defaultdb?ssl-mode=REQUIRED   (Aiven "Service URI")
  INLET_DB_SSL_CA     the CA certificate text (Aiven "CA certificate"), so the TLS connection is verified
"""
import os
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file():
    env = BASE_DIR / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

ENV = os.getenv("INLET_ENV", "development")
IS_PROD = ENV == "production"


def _mysql_settings():
    url = os.getenv("INLET_DATABASE_URL") or os.getenv("DATABASE_URL")
    if url:
        u = urlparse(url)
        settings = {"host": u.hostname, "port": u.port or 3306, "user": unquote(u.username or ""),
                    "password": unquote(u.password or "")}
        ssl_mode = (parse_qs(u.query).get("ssl-mode") or parse_qs(u.query).get("sslmode") or [""])[0].upper()
    else:
        settings = {
            "host": os.getenv("INLET_DB_HOST", "127.0.0.1"),
            "port": int(os.getenv("INLET_DB_PORT", "3307")),
            "user": os.getenv("INLET_DB_USER", "inlet"),
            "password": os.getenv("INLET_DB_PASSWORD", "inlet_dev"),
        }
        ssl_mode = os.getenv("INLET_DB_SSL", "").upper()

    ca_text = os.getenv("INLET_DB_SSL_CA", "").strip()
    if ca_text:                                   # verified TLS (recommended for Aiven)
        ca_file = Path(tempfile.gettempdir()) / "inlet-db-ca.pem"
        ca_file.write_text(ca_text.replace("\\n", "\n") + "\n")
        settings["ssl"] = {"ca": str(ca_file)}
    elif ssl_mode in ("REQUIRED", "REQUIRE", "1", "TRUE"):
        settings["ssl"] = {"check_hostname": False}   # encrypted, certificate not verified
        settings["ssl_verify_cert"] = False
    return settings


MYSQL = _mysql_settings()
META_DB = os.getenv("INLET_META_DB", "inlet_meta")
DATA_DB = os.getenv("INLET_DATA_DB", "inlet_data")

DATA_DIR = Path(os.getenv("INLET_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
INBOX_DIR = DATA_DIR / "inbox"
SAMPLES_DIR = BASE_DIR / "samples"
INBOX_POLL_SECONDS = 4
UPLOAD_TTL_HOURS = 24
MAX_UPLOAD_MB = int(os.getenv("INLET_MAX_UPLOAD_MB", "25"))
WATCHER_ENABLED = os.getenv("INLET_WATCHER", "1") not in ("0", "false", "False")

for d in (UPLOAD_DIR, INBOX_DIR):
    d.mkdir(parents=True, exist_ok=True)
