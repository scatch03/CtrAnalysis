import os
from pathlib import Path


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


DATA_DIR = Path(os.environ.get("CTR_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
RUNS_DIR = DATA_DIR / "runs"
SCRIPT_PATH = Path(os.environ.get("CTR_SCRIPT", Path(__file__).resolve().parents[2] / "ctr_analysis.py"))
STATIC_DIR = Path(os.environ.get("CTR_STATIC_DIR", Path(__file__).resolve().parents[1] / "static"))

MAX_CONCURRENT_RUNS = max(1, _int("CTR_MAX_CONCURRENT_RUNS", 1))
MAX_UPLOAD_MB = _int("CTR_MAX_UPLOAD_MB", 2048)
WEB_DPI = _int("CTR_WEB_DPI", 110)          # PNG previews of the publication figures
SCATTER_SAMPLE = _int("CTR_SCATTER_SAMPLE", 4000)  # raw points shipped to the browser for fig4

# Host names the app answers to. A page on another site can point its own domain at 127.0.0.1 (DNS rebinding)
# and would then read every run; refusing unknown Host headers closes that. Extend with CTR_ALLOWED_HOSTS
# (comma-separated; ".example.org" also matches subdomains; "*" turns the check off) behind a reverse proxy.
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
ALLOWED_HOSTS = tuple(h.strip().lower().rstrip(".") for h in os.environ.get("CTR_ALLOWED_HOSTS", "").split(",") if h.strip())


def hostname_of(host):
    """Host header or URL netloc → bare lower-case host name (no port, no IPv6 brackets)."""
    h = (host or "").strip().lower()
    if h.startswith("["):
        return h[1:h.find("]")] if "]" in h else h
    return h.rsplit(":", 1)[0].rstrip(".") if ":" in h else h.rstrip(".")


def host_allowed(hostname):
    if "*" in ALLOWED_HOSTS:
        return True
    if not hostname:
        return False
    if hostname in LOCAL_HOSTS or hostname.endswith(".localhost"):
        return True
    return any(hostname == a.lstrip(".") or (a.startswith(".") and hostname.endswith(a)) for a in ALLOWED_HOSTS)


# accepted upload suffixes — pandas infers compression from the extension
UPLOAD_SUFFIXES = (".csv", ".txt", ".csv.gz", ".csv.bz2", ".csv.xz", ".csv.zip",
                   ".gz", ".bz2", ".xz", ".zip")
