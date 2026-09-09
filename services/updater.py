"""Dependency auto-updater.

Checks the installed versions of every package in requirements.txt against
the latest release on PyPI, and can optionally upgrade them in place.

Safety design:
  * fresh installs always use the pins in requirements.txt (known good);
  * /update apply and AUTO_UPDATE=true install the *latest* releases
    instead — the pins remain the rollback baseline (re-run install.sh);
  * after a successful upgrade the bot sends admins a note and exits via
    SIGTERM, which systemd / Docker turn into a clean restart;
  * a restart-loop guard (stats key last_auto_restart, 4 h) makes sure a
    flaky upgrade can never make the bot bounce forever.
"""

import asyncio
import importlib.metadata
import logging
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import requests

log = logging.getLogger(__name__)

REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"
RESTART_GUARD_SECONDS = 4 * 3600


def core_packages() -> list:
    """Package specs (with extras, without version pins) from requirements.txt."""
    specs = []
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        spec = re.split(r"[~>=<!\s]", line, 1)[0]
        if spec:
            specs.append(spec)
    return specs


def version_key(version: str) -> tuple:
    """Numeric comparison key: '22.10' -> (22, 10) so 22.10 > 22.8."""
    return tuple(int(part) for part in re.findall(r"\d+", version))


def is_outdated(installed: str, latest: str) -> bool:
    try:
        return version_key(latest) > version_key(installed)
    except (TypeError, ValueError):
        return False


def _pypi_latest(pkg: str) -> str | None:
    name = pkg.split("[")[0]
    try:
        resp = requests.get(
            f"https://pypi.org/pypi/{name}/json", timeout=15
        )
        if resp.status_code == 200:
            return resp.json()["info"]["version"]
    except Exception as exc:  # noqa: BLE001
        log.debug("pypi check failed for %s: %s", name, exc)
    return None


def _installed_version(pkg: str) -> str:
    name = pkg.split("[")[0]
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


async def check_updates() -> list:
    """List of {pkg, installed, latest, outdated} for every requirement."""
    result = []

    async def _one(pkg: str):
        latest = await asyncio.to_thread(_pypi_latest, pkg)
        installed = await asyncio.to_thread(_installed_version, pkg)
        outdated = bool(
            latest
            and installed != "not installed"
            and is_outdated(installed, latest)
        )
        result.append({"pkg": pkg, "installed": installed,
                       "latest": latest or "?", "outdated": outdated})

    await asyncio.gather(*(_one(pkg) for pkg in core_packages()))
    result.sort(key=lambda item: (not item["outdated"], item["pkg"]))
    return result


async def apply_updates() -> tuple:
    """Upgrade every requirement to its latest release inside this venv.

    Returns (ok, log_tail). Never raises.
    """
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade",
           "--disable-pip-version-check", *core_packages()]
    log.info("applying updates: %s", " ".join(cmd))

    def _run():
        try:
            return subprocess.run(
                cmd, capture_output=True, text=True, timeout=900
            )
        except subprocess.TimeoutExpired:
            return None

    proc = await asyncio.to_thread(_run)
    if proc is None:
        return False, "pip timed out after 900s"
    tail = ((proc.stdout or "") + (proc.stderr or ""))[-1500:]
    return proc.returncode == 0, tail


async def graceful_restart(db) -> bool:
    """Exit via SIGTERM so systemd/Docker restart us. Loop-guarded.

    Returns True when the restart was triggered, False when suppressed
    (restart loop protection or already restarted recently).
    """
    try:
        stats = await db.stats_all()
        last = int(stats.get("last_auto_restart", 0))
    except Exception:  # noqa: BLE001
        last = 0
    if time.time() - last < RESTART_GUARD_SECONDS:
        log.warning("auto-restart suppressed (guard: %ss)", RESTART_GUARD_SECONDS)
        return False
    await db.stat_set("last_auto_restart", int(time.time()))

    async def _stop():
        await asyncio.sleep(2)  # let the notification reach Telegram first
        log.info("graceful restart via SIGTERM")
        os.kill(os.getpid(), signal.SIGTERM)

    asyncio.get_running_loop().create_task(_stop())
    return True
