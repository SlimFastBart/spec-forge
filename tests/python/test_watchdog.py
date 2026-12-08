"""The dashboard watchdog: decision, process selection, log line, restart and loop (DECISIONS 081).

Port of core/watchdog_lib.ps1 (Get-WatchdogAction, Select-DashboardProcess, Format-WatchdogLogLine, Write-WatchdogLog,
Set-WatchdogAttentionLines, Select-StaleTestServer, Invoke-TestServerCleanup, Invoke-WatchdogRestart,
Invoke-WatchdogLoop, Stop-DashboardOnPort). Process listing, kill, start and the health probe sit behind WatchdogSys,
which tests replace; time and sleep are passed in."""

import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from spec_forge.watchdog import (
    GIVE_UP_TEXT,
    Proc,
    StaleEntry,
    WatchdogSys,
    attention_lines,
    cleanup_test_servers,
    dashboard_health,
    format_log_line,
    select_dashboard_process,
    select_stale_test_server,
    stop_dashboard_on_port,
    watchdog_action,
    watchdog_loop,
    watchdog_restart,
    write_watchdog_log,
)

T0 = datetime(2026, 1, 1, 12, 0, 0)


def test_action_decisions() -> None:
    bad = [True, False, False, False]
    started = T0 - timedelta(hours=1)
    assert watchdog_action(bad, T0, started, 0, off=True).reason == "DASHBOARD_OFF"
    assert watchdog_action(bad, T0, T0 - timedelta(seconds=10), 0).reason == "startup grace"
    assert watchdog_action([False, False], T0, started, 0).reason == "2 failed"
    assert watchdog_action([False, False, True], T0, started, 0).reason == "0 failed"
    restart = watchdog_action(bad, T0, started, 2)
    assert (restart.action, restart.reason) == ("restart", "3 failed checks in a row")
    give_up = watchdog_action([False] * 5, T0, started, 3)
    assert (give_up.action, give_up.reason, give_up.text) == (
        "give-up",
        "5 failed checks, 3 restarts in the last hour",
        GIVE_UP_TEXT,
    )
    assert watchdog_action(bad, T0, started, 0).action == "restart"


def test_only_the_dashboard_of_the_port_is_selected() -> None:
    procs = [
        Proc(1, "powershell.exe", "x progress.ps1 -NoOpen"),
        Proc(2, "powershell.exe", "x progress.ps1 -Port 9000"),
        Proc(3, "powershell.exe", "x other.ps1 -Port 8765"),
        Proc(4, "powershell.exe", ""),
    ]
    assert [p.pid for p in select_dashboard_process(procs, 8765)] == [1]
    assert [p.pid for p in select_dashboard_process(procs, 9000)] == [2]


def test_log_line_and_attention_lines(tmp_path: Path) -> None:
    line = format_log_line(T0, "3 failed\tchecks", [5, 6], [], "ok\nafter 2 s")
    assert line == "2026-01-01T12:00:00\t3 failed checks\t5,6\t-\tok after 2 s"
    log = tmp_path / "wd.log"
    assert write_watchdog_log(log, line) and write_watchdog_log(log, "second")
    assert log.read_text(encoding="utf-8") == line + "\nsecond\n"
    assert write_watchdog_log(tmp_path / "missing" / "wd.log", "x") is False
    assert attention_lines(["a", "", "dashboard watchdog: old", "b"], "dashboard watchdog: new") == [
        "a",
        "b",
        "dashboard watchdog: new",
    ]
    assert attention_lines(["dashboard watchdog: old"], "") == []


def test_stale_test_servers() -> None:
    now = T0
    long_ago = now - timedelta(minutes=30)
    repo = "/work/Repo"
    procs = [
        Proc(10, "dotnet", f"dotnet {repo}/x", long_ago),
        Proc(11, "dotnet", "dotnet /elsewhere/x", long_ago),
        Proc(12, "dotnet", f"dotnet {repo}/y", now),
        Proc(13, "dotnet", f"dotnet {repo}/z", long_ago + timedelta(minutes=10)),
    ]
    entries = [
        StaleEntry(10, "/tmp/r1", long_ago, "l10"),
        StaleEntry(11, "/tmp/r2", long_ago, "l11"),
        StaleEntry(12, "/tmp/r3", now - timedelta(minutes=1), "l12"),
        StaleEntry(13, "/tmp/r4", long_ago, "l13"),
        StaleEntry(14, "/tmp/r5", long_ago, "l14"),
    ]
    picked = select_stale_test_server(entries, procs, repo + "/", now, {"/tmp/r1": 99.0})
    assert [p.pid for p in picked] == [10]
    busy = select_stale_test_server(entries[:1], procs, repo, now, {"/tmp/r1": 3.0})
    assert busy == []


class FakeSys:
    def __init__(self, procs: list[Proc] | None = None, probes: list[bool] | None = None) -> None:
        self.procs = procs or []
        self.killed: list[int] = []
        self.started: list[tuple[Path, int]] = []
        self.probes = probes
        self.probe_calls = 0

    def sys(self) -> WatchdogSys:
        return WatchdogSys(list_processes=self._list, kill=self.killed.append, start=self._start, probe=self._probe)

    def _list(self) -> list[Proc]:
        return list(self.procs)

    def _start(self, root: Path, port: int) -> None:
        self.started.append((root, port))

    def _probe(self, port: int, timeout: float) -> bool:
        self.probe_calls += 1
        if self.probes is None:
            return False
        return self.probes.pop(0) if self.probes else True


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_cleanup_kills_stale_servers_and_keeps_the_rest(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    reports.mkdir(parents=True)
    old = T0 - timedelta(minutes=40)
    fresh = T0 - timedelta(minutes=2)
    root = str(tmp_path)
    (reports / "test_servers.log").write_text(
        f"10\t8000\t-\t{old.isoformat()}\n11\t8001\t-\t{fresh.isoformat()}\nbad line\n12\t8002\t-\t{old.isoformat()}\n",
        encoding="utf-8",
    )
    fake = FakeSys([Proc(10, "dotnet", f"dotnet {root}/a", old), Proc(11, "dotnet", f"dotnet {root}/b", fresh)])
    killed = cleanup_test_servers(tmp_path, fake.sys(), reports, T0)
    assert killed == [10] and fake.killed == [10]
    assert (reports / "test_servers.log").read_text(encoding="utf-8") == f"11\t8001\t-\t{fresh.isoformat()}\n"
    assert cleanup_test_servers(tmp_path, fake.sys(), tmp_path / "nowhere", T0) == []


def test_restart_stops_the_dashboard_starts_it_and_logs(tmp_path: Path) -> None:
    reports = tmp_path / "Docs/Reports"
    reports.mkdir(parents=True)
    fake = FakeSys(
        [Proc(7, "powershell.exe", "progress.ps1 -Port 8765"), Proc(8, "powershell.exe", "other.ps1")], [False, True]
    )
    clock = Clock()
    seen: list[tuple[str, str, str]] = []
    result = watchdog_restart(
        tmp_path, 8765, fake.sys(), "3 failed checks in a row", reports,
        record=lambda *a: seen.append(a), clock=clock, sleep=clock.sleep,
    )  # fmt: skip
    assert fake.killed == [7] and fake.started == [(tmp_path, 8765)]
    assert (result.pids, result.orphans, result.result) == ([7], [], "ok after 0 s")
    line = (reports / "dashboard_watchdog.log").read_text(encoding="utf-8")
    assert line == "2026-01-01T12:00:00\t3 failed checks in a row\t7\t-\tok after 0 s\n"
    assert seen == [("dashboard-restart", "-", "watchdog")]


def test_restart_that_never_answers_says_so(tmp_path: Path) -> None:
    reports = tmp_path / "r"
    reports.mkdir()
    clock = Clock()
    out = watchdog_restart(tmp_path, 8765, FakeSys().sys(), "why", reports, wait_sec=2, clock=clock, sleep=clock.sleep)
    assert out.result == "no answer in 2 s"


def test_a_start_that_raises_is_a_failed_start(tmp_path: Path) -> None:
    reports = tmp_path / "r"
    reports.mkdir()

    def boom(root: Path, port: int) -> None:
        raise OSError("no powershell")

    sys_ = WatchdogSys(list_processes=list, kill=lambda pid: None, start=boom, probe=lambda p, t: False)
    clock = Clock()
    out = watchdog_restart(tmp_path, 8765, sys_, "why", reports, clock=clock, sleep=clock.sleep)
    assert out.result == "start failed: no powershell"


def test_stop_dashboard_on_port_spares_the_caller() -> None:
    fake = FakeSys([Proc(1, "p", "progress.ps1"), Proc(2, "p", "progress.ps1"), Proc(3, "p", "progress.ps1 -Port 9")])
    assert stop_dashboard_on_port(8765, fake.sys(), own_pid=2) == [1]
    assert fake.killed == [1]


def run_loop(
    tmp_path: Path, fake: FakeSys, clock: Clock, max_seconds: float = 0, parent_alive: Callable[[], bool] | None = None
) -> None:
    (tmp_path / "inbox").mkdir(exist_ok=True)
    (tmp_path / "reports").mkdir(exist_ok=True)
    watchdog_loop(
        tmp_path,
        8765,
        fake.sys(),
        tmp_path / "inbox",
        tmp_path / "reports",
        grace_sec=0,
        wait_sec=1,
        max_seconds=max_seconds,
        parent_alive=parent_alive,
        clock=clock,
        sleep=clock.sleep,
    )


def test_loop_restarts_three_times_gives_up_then_clears_when_healthy(tmp_path: Path) -> None:
    clock = Clock()
    heal = T0 + timedelta(seconds=600)

    class Fake(FakeSys):
        def _probe(self, port: int, timeout: float) -> bool:
            self.probe_calls += 1
            return clock() >= heal

    fake = Fake()
    run_loop(tmp_path, fake, clock, max_seconds=700)
    assert len(fake.started) == 3
    log = (tmp_path / "reports" / "dashboard_watchdog.log").read_text(encoding="utf-8")
    assert log.count("gave up") == 1 and log.count("\n") == 4
    assert (tmp_path / "reports" / "needs_attention.txt").read_text(encoding="utf-8") == ""


def test_loop_gives_up_and_leaves_the_attention_line(tmp_path: Path) -> None:
    clock = Clock()
    fake = FakeSys()
    run_loop(tmp_path, fake, clock, max_seconds=500)
    assert len(fake.started) == 3
    assert (tmp_path / "reports" / "needs_attention.txt").read_text(encoding="utf-8") == GIVE_UP_TEXT + "\n"


def test_dashboard_off_disables_the_checks(tmp_path: Path) -> None:
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "DASHBOARD_OFF").write_text("", encoding="utf-8")
    fake = FakeSys()
    run_loop(tmp_path, fake, Clock(), max_seconds=200)
    assert fake.probe_calls == 0 and fake.started == []


def test_loop_leaves_when_the_parent_is_gone(tmp_path: Path) -> None:
    fake = FakeSys()
    run_loop(tmp_path, fake, Clock(), parent_alive=lambda: False)
    assert fake.probe_calls == 0


def test_dashboard_health_is_true_only_for_a_200() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200 if self.path == "/api/health" else 500)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        assert dashboard_health(port, 2) is True
    finally:
        server.shutdown()
        server.server_close()
    assert dashboard_health(port, 1) is False
