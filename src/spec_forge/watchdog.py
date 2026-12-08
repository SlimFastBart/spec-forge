"""The dashboard watchdog: a hung dashboard is stopped and started again with no human step (DECISIONS 081).

Port of core/watchdog_lib.ps1. Process listing, killing, starting and the health probe sit behind WatchdogSys, which a
test replaces; the clock and sleep are passed in so a test runs the loop in no time. Times are naive local datetimes,
as Get-Date was. The real process functions (CIM listing, Stop-Process, Start-Process) belong to the platform adapter
and are not ported here; dashboard_health is.
"""

from __future__ import annotations

import logging
import re
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

FAIL_LIMIT = 3  # failed checks in a row = hung
GRACE_SEC = 60  # no action this soon after the dashboard was started
MAX_PER_HOUR = 3  # automatic restarts per hour, then give up
STALE_SERVER_MINUTES = 15
GIVE_UP_TEXT = (
    "dashboard watchdog: gave up after 3 automatic restarts in one hour; restart it by hand "
    "(agent\\bin\\restart_dashboard.bat)"
)


@dataclass(frozen=True)
class Proc:
    pid: int
    name: str = ""
    command_line: str = ""
    created: datetime | None = None


@dataclass(frozen=True)
class StaleEntry:
    """One registered test server: pid, its temp root ('-' = none), when it started and the log line it came from."""

    pid: int
    root: str
    started: datetime
    line: str


@dataclass(frozen=True)
class WatchdogAction:
    action: str
    reason: str
    text: str = ""


@dataclass(frozen=True)
class RestartResult:
    pids: list[int]
    orphans: list[int]
    result: str


@dataclass(frozen=True)
class WatchdogSys:
    list_processes: Callable[[], Sequence[Proc]]
    kill: Callable[[int], object]
    start: Callable[[Path, int], object]
    probe: Callable[[int, float], bool]


def watchdog_action(
    history: Sequence[bool],
    now: datetime,
    started_at: datetime,
    restarts_last_hour: int,
    off: bool = False,
    grace_sec: float = GRACE_SEC,
) -> WatchdogAction:
    """What to do now. history = check results oldest first (True = answered 200)."""
    if off:
        return WatchdogAction("none", "DASHBOARD_OFF")
    if (now - started_at).total_seconds() < grace_sec:
        return WatchdogAction("none", "startup grace")
    fails = 0
    for ok in reversed(history):
        if ok:
            break
        fails += 1
    if fails < FAIL_LIMIT:
        return WatchdogAction("none", f"{fails} failed")
    if restarts_last_hour >= MAX_PER_HOUR:
        reason = f"{fails} failed checks, {restarts_last_hour} restarts in the last hour"
        return WatchdogAction("give-up", reason, GIVE_UP_TEXT)
    return WatchdogAction("restart", f"{fails} failed checks in a row")


def select_dashboard_process(procs: Sequence[Proc], port: int, marker: str = r"progress\.ps1") -> list[Proc]:
    """The dashboard server processes for port (the marker in the command line, its -Port or the default 8765)."""
    out: list[Proc] = []
    for proc in procs:
        if not re.search(marker, proc.command_line, re.IGNORECASE):
            continue
        found = re.search(r"-Port\s+(\d+)", proc.command_line, re.IGNORECASE)
        if (int(found.group(1)) if found else 8765) == port:
            out.append(proc)
    return out


def format_log_line(time_: datetime, reason: str, pids: Sequence[int], orphans: Sequence[int], result: str) -> str:
    """One tab-separated line: time, reason, pids killed, orphans killed, result."""

    def join(values: Sequence[int]) -> str:
        return ",".join(str(value) for value in values if value) or "-"

    fields = [time_.isoformat(timespec="seconds"), reason, join(pids), join(orphans), result]
    return "\t".join(re.sub(r"[\t\r\n]", " ", field) for field in fields)


def write_watchdog_log(file: Path, line: str) -> bool:
    """Append a line to the watchdog log. Never raises: a logging error must not stop the loop."""
    try:
        with file.open("ab") as handle:
            handle.write((line + "\n").encode("utf-8"))
    except OSError as error:
        log.warning("watchdog log failed: %s", error)
        return False
    return True


def attention_lines(lines: Sequence[str], text: str) -> list[str]:
    """needs_attention lines with the watchdog line dropped, then text added when it is not empty."""
    out = [line for line in lines if line and not re.match(r"dashboard watchdog:", line, re.IGNORECASE)]
    if text:
        out.append(text)
    return out


def dashboard_health(port: int, timeout_sec: float = 5) -> bool:
    """One GET /api/health with a timeout; True only for a 200."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=timeout_sec) as response:
            return bool(response.status == 200)
    except Exception:  # any failure to answer counts as a failed check
        return False


def select_stale_test_server(
    entries: Sequence[StaleEntry],
    procs: Sequence[Proc],
    repo: str,
    now: datetime,
    root_age: Mapping[str, float],
    minutes: float = STALE_SERVER_MINUTES,
) -> list[Proc]:
    """Registered servers to kill: still running under that pid (created within 60 s of the registered start, so a
    reused pid is never hit), command line holds repo, registered over `minutes` ago, temp root gone or untouched for
    `minutes` (root_age: root to minutes since its last write; missing = gone)."""
    repo_text = repo.rstrip("\\/").lower()
    by_id = {proc.pid: proc for proc in procs}
    out: list[Proc] = []
    for entry in entries:
        proc = by_id.get(entry.pid)
        if proc is None or not repo_text or repo_text not in proc.command_line.lower():
            continue
        if (now - entry.started).total_seconds() / 60 < minutes:
            continue
        if proc.created and abs((proc.created - entry.started).total_seconds()) > 60:
            continue
        age = root_age.get(entry.root)
        if age is not None and age < minutes:
            continue
        out.append(proc)
    return out


def cleanup_test_servers(root: Path, sys: WatchdogSys, reports_dir: Path, now: datetime) -> list[int]:
    """Kill the stale registered test servers (test_servers.log: pid, port, root, started), then keep only the lines
    of servers still running. Returns the killed pids."""
    file = reports_dir / "test_servers.log"
    if not file.exists():
        return []
    entries: list[StaleEntry] = []
    for line in file.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 4 and fields[0].isdigit():
            try:
                entries.append(StaleEntry(int(fields[0]), fields[2], datetime.fromisoformat(fields[3]), line))
            except ValueError:
                continue
    procs = list(sys.list_processes())
    root_age: dict[str, float] = {}
    for entry in entries:
        folder = Path(entry.root)
        if entry.root != "-" and folder.exists():
            root_age[entry.root] = (now - datetime.fromtimestamp(folder.stat().st_mtime)).total_seconds() / 60
    killed: list[int] = []
    for proc in select_stale_test_server(entries, procs, str(root), now, root_age):
        try:
            sys.kill(proc.pid)
            killed.append(proc.pid)
        except Exception as error:  # a failed kill must not stop the cleanup
            log.warning("test server kill %s failed: %s", proc.pid, error)
    alive = {proc.pid for proc in procs}
    keep = [entry.line for entry in entries if entry.pid in alive and entry.pid not in killed]
    try:
        file.write_bytes("".join(f"{line}\n" for line in keep).encode("utf-8"))
    except OSError as error:
        log.warning("test_servers.log rewrite failed: %s", error)
    return killed


def watchdog_restart(
    root: Path,
    port: int,
    sys: WatchdogSys,
    reason: str,
    reports_dir: Path,
    wait_sec: float = 30,
    timeout_sec: float = 5,
    record: Callable[[str, str, str], object] | None = None,
    clock: Callable[[], datetime] = datetime.now,
    sleep: Callable[[float], None] = time.sleep,
) -> RestartResult:
    """Stop the dashboard, kill stale test servers, start it again, wait up to wait_sec for a 200."""
    begun = clock()
    dashboards = select_dashboard_process(list(sys.list_processes()), port)
    for proc in dashboards:
        try:
            sys.kill(proc.pid)
        except Exception as error:  # keep going: the start below may still work
            log.warning("watchdog kill %s failed: %s", proc.pid, error)
    orphans = cleanup_test_servers(root, sys, reports_dir, begun)
    result = "start failed"
    try:
        sys.start(root, port)
        deadline = clock() + timedelta(seconds=wait_sec)
        result = f"no answer in {wait_sec:g} s"
        while clock() < deadline:
            if sys.probe(port, timeout_sec):
                result = f"ok after {int((clock() - begun).total_seconds())} s"
                break
            sleep(0.5)
    except Exception as error:
        result = f"start failed: {error}"
    pids = [proc.pid for proc in dashboards]
    write_watchdog_log(reports_dir / "dashboard_watchdog.log", format_log_line(begun, reason, pids, orphans, result))
    if record is not None:
        record("dashboard-restart", "-", "watchdog")
    print(f"WATCHDOG-RESTART: {result}")
    return RestartResult(pids, orphans, result)


def _write_attention(file: Path, text: str) -> None:
    try:
        lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
        new = attention_lines(lines, text)
        file.write_bytes(("\n".join(new) + ("\n" if new else "")).encode("utf-8"))
    except OSError as error:
        log.warning("needs_attention write failed: %s", error)


def watchdog_loop(
    root: Path,
    port: int,
    sys: WatchdogSys,
    inbox_dir: Path,
    reports_dir: Path,
    interval_sec: float = 30,
    timeout_sec: float = 5,
    grace_sec: float = GRACE_SEC,
    wait_sec: float = 30,
    max_seconds: float = 0,
    parent_alive: Callable[[], bool] | None = None,
    record: Callable[[str, str, str], object] | None = None,
    clock: Callable[[], datetime] = datetime.now,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """One check every interval_sec. max_seconds above 0 leaves after that long (tests); parent_alive returning False
    leaves when the owner process is gone. inbox/DASHBOARD_OFF disables the checks. A tick that fails is logged and
    never stops the loop."""
    attention = reports_dir / "needs_attention.txt"
    started = clock()
    started_at = started
    history: list[bool] = []
    restarts: list[datetime] = []
    gave_up = False
    while True:
        try:
            if max_seconds > 0 and (clock() - started).total_seconds() >= max_seconds:
                return
            if parent_alive is not None and not parent_alive():
                return
            off = (inbox_dir / "DASHBOARD_OFF").exists()
            ok = True if off else bool(sys.probe(port, timeout_sec))
            history.append(ok)
            del history[:-10]
            if ok and gave_up:
                gave_up = False
                _write_attention(attention, "")
            now = clock()
            restarts = [moment for moment in restarts if (now - moment).total_seconds() / 3600 < 1]
            decision = watchdog_action(history, now, started_at, len(restarts), off, grace_sec)
            if decision.action == "restart":
                watchdog_restart(
                    root, port, sys, decision.reason, reports_dir, wait_sec, timeout_sec, record, clock, sleep
                )
                restarts.append(now)
                started_at = clock()
                history.clear()
            elif decision.action == "give-up" and not gave_up:
                gave_up = True
                print(f"WATCHDOG-GIVE-UP: {decision.reason}")
                line = format_log_line(now, decision.reason, [], [], "gave up")
                write_watchdog_log(reports_dir / "dashboard_watchdog.log", line)
                _write_attention(attention, decision.text)
        except Exception as error:  # never stops the loop
            log.warning("watchdog tick failed: %s", error)
        sleep(interval_sec)


def stop_dashboard_on_port(port: int, sys: WatchdogSys, own_pid: int | None = None) -> list[int]:
    """Stop only the dashboard serving port, never test servers on other ports. Returns the stopped pids."""
    found = select_dashboard_process([p for p in sys.list_processes() if p.pid != own_pid], port)
    for proc in found:
        try:
            sys.kill(proc.pid)
        except Exception as error:
            log.warning("stop dashboard %s failed: %s", proc.pid, error)
    return [proc.pid for proc in found]
