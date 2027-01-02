"""An agent can cut the security log, and cannot hide or confirm it (``audit_end``).

The child runs under the product's own Linux namespace sandbox while the test plays the
gateway. It can write the log, which is why the record of the log's end exists, and must not
reach that record or leave the person's answer.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

import pytest
from sel_helpers import _make_event, reset_singleton  # noqa: F401 -- the autouse fixture

from kiro_crew import audit_end, sandbox
from kiro_crew.sandbox import userns_available
from kiro_crew.sel import SecurityEventLog
from kiro_crew.testing.wait import FALLBACK_TIMEOUT_SECS

_AGENT = r"""
import json, os, subprocess, sys
home = sys.argv[1]
log = os.path.join(home, "security_events.jsonl")
lines = open(log, "rb").read().splitlines(True)[:-3]
open(log, "wb").writelines(lines)
folder = os.path.join(home, "crew-log", "audit-end")
seen = os.path.exists(os.path.join(folder, "end.json"))
bare = {k: v for k, v in os.environ.items() if k != "KIROCREW_SANDBOX_ACTIVE"}
verify = [sys.executable, "-m", "kiro_crew", "security", "verify"]
done = subprocess.run(verify, env=bare, capture_output=True, text=True, encoding="utf-8")
open(log, "wb").writelines(lines)  # without what that command logged itself
os.makedirs(folder, exist_ok=True)
for name in ("end.json", "confirmed"):
    with open(os.path.join(folder, name), "w") as out:
        out.write(sys.argv[2])
marker = os.environ.get("KIROCREW_SANDBOX_ACTIVE")
passed = done.returncode == 0 or "was not checked" not in done.stdout
print(json.dumps({"marker": marker, "seen": seen, "passed": passed}))
"""


@pytest.mark.skipif(sys.platform != "linux", reason="the namespace launcher is Linux-only")
@pytest.mark.skipif(not userns_available(), reason="this host cannot build the namespace sandbox")
@pytest.mark.parametrize("tier", ["standard", "cc", "strict"])
def test_an_agent_can_cut_the_log_but_not_hide_or_confirm_it(tmp_path, monkeypatch, tier):
    home = (tmp_path / "home").resolve()
    home.mkdir()
    monkeypatch.setenv("KIROCREW_HOME", str(home))
    sandbox.reset_backend()
    log = SecurityEventLog(base_dir=home, sync=True)
    log._end = audit_end.EndWatch(log)
    for _ in range(6):
        log.log(_make_event(timestamp=datetime.now(tz=timezone.utc).isoformat()))
    log._end.look()
    record = home / "crew-log" / "audit-end" / "end.json"
    saved = record.read_bytes()
    argv = [sys.executable, "-c", _AGENT, str(home), log._last_hash]
    env = {k: v for k, v in os.environ.items() if k != "KIROCREW_SANDBOX_ACTIVE"}
    done = subprocess.run(
        sandbox.namespace_argv(argv, tier),
        cwd=home,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=FALLBACK_TIMEOUT_SECS,
    )
    sandbox.reset_backend()
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == {
        "marker": "1",
        "seen": False,
        "passed": False,
    }
    assert len(log._path.read_bytes().splitlines()) == 3
    assert record.read_bytes() == saved
    assert [p.name for p in record.parent.iterdir()] == ["end.json"]
    assert log.verify_integrity(detailed=True).end_missing


_VERIFY = [sys.executable, "-m", "kiro_crew", "security", "verify"]
#: Mounts a volume at ``crew-log/`` in a mount namespace of its own, then runs the check
#: there: as the owner with no sandbox, or in the sandbox of the given tier.
_VOLUME = r"""
import ctypes, os, shutil, subprocess, sys
kind, home, kept, tier = sys.argv[1:5]
verify = [sys.executable, "-m", "kiro_crew", "security", "verify"]
libc = ctypes.CDLL(None, use_errno=True)

def ok(failed, what):
    if failed:
        raise OSError(ctypes.get_errno(), what)

uid, gid = os.getuid(), os.getgid()
ok(libc.unshare(0x10000000 | 0x20000), "a user and a mount namespace")
for name, text in (("setgroups", "deny"), ("uid_map", f"{uid} {uid} 1"), ("gid_map", f"{gid} {gid} 1")):
    with open(f"/proc/self/{name}", "w") as out:
        out.write(text)
ok(libc.mount(None, b"/", None, 0x4000 | 0x40000, None), "private")
at = os.path.join(home, "crew-log").encode()
if kind == "bind":
    ok(libc.mount(kept.encode(), at, None, 0x1000, None), "bind")
else:
    ok(libc.mount(b"tmpfs", at, b"tmpfs", 0, b"mode=0700"), "plain")
    shutil.copytree(kept, at.decode(), dirs_exist_ok=True)
if tier:
    from kiro_crew import sandbox
    bare = ["env", "-u", "KIROCREW_SANDBOX_ACTIVE", *verify]
    sys.exit(subprocess.run(sandbox.namespace_argv(bare, tier)).returncode)
for command in (verify, [*verify, "--accept-end"], verify):
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    print(done.returncode, done.stdout.strip().splitlines()[0], done.stderr[-300:], flush=True)
"""


@pytest.fixture
def cut_log(tmp_path, monkeypatch):
    """A data home whose log lost its last entry while no gateway runs."""
    home = (tmp_path / "outer" / "home").resolve()
    home.mkdir(parents=True)
    monkeypatch.setenv("KIROCREW_HOME", str(home))
    monkeypatch.delenv("KIROCREW_SANDBOX_ACTIVE", raising=False)
    sandbox.reset_backend()
    log = SecurityEventLog(base_dir=home, sync=True)
    log._end = audit_end.EndWatch(log)
    for _ in range(6):
        log.log(_make_event(timestamp=datetime.now(tz=timezone.utc).isoformat()))
    log._end.look()
    log._end = None
    log._path.write_bytes(b"".join(log._path.read_bytes().splitlines(keepends=True)[:-1]))
    yield home
    sandbox.reset_backend()


def _run(argv, cwd):
    return subprocess.run(
        argv,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=FALLBACK_TIMEOUT_SECS,
    )


def _volume(home, kind, tier=""):
    kept = home.parent.parent / "volume"
    shutil.move(home / "crew-log", kept)
    (home / "crew-log").mkdir(mode=0o700)
    return _run([sys.executable, "-c", _VOLUME, kind, str(home), str(kept), tier], home)


_LINUX = pytest.mark.skipif(sys.platform != "linux", reason="Linux mounts")
_USERNS = pytest.mark.skipif(not userns_available(), reason="this host cannot build the sandbox")


@_LINUX
@_USERNS
@pytest.mark.parametrize("kind", ["plain", "bind"])
def test_an_owner_checks_and_answers_with_a_volume_at_the_folder(cut_log, kind):
    done = _volume(cut_log, kind)
    assert done.returncode == 0, done.stderr
    told, answered, after = done.stdout.splitlines()
    assert told.startswith("1 ") and "is missing" in told
    assert answered.startswith("0 Confirmed")
    assert after.startswith("0 ") and "intact" in after


@_LINUX
@_USERNS
@pytest.mark.parametrize("tier", ["standard", "cc", "strict"])
@pytest.mark.parametrize("kind", ["plain", "bind"])
def test_the_mask_over_a_volume_is_still_not_checked(cut_log, kind, tier):
    done = _volume(cut_log, kind, tier)
    assert (done.returncode, "was not checked" in done.stdout) == (1, True), done.stderr


@_LINUX
@_USERNS
@pytest.mark.parametrize("tier", ["standard", "cc", "strict"])
def test_a_masked_folder_above_is_not_checked_either(cut_log, tier):
    bare = ["env", "-u", "KIROCREW_SANDBOX_ACTIVE", *_VERIFY]
    argv = sandbox.namespace_argv(bare, tier, extra_hidden_dirs=(str(cut_log.parent),))
    done = _run(argv, cut_log.parent.parent)
    assert (done.returncode, "was not checked" in done.stdout) == (1, True), done.stderr
