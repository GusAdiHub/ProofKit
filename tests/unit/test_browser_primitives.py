import asyncio
from pathlib import Path

import pytest

from proofkit.automation.browser import (
    CancelToken,
    OperationCancelledError,
    OperationTimeoutError,
    ProfileLock,
    ProfileLockedError,
    run_bounded,
)
from proofkit.evidence.capture import write_atomic


def test_profile_lock_is_exclusive(tmp_path: Path) -> None:
    first = ProfileLock(tmp_path / "p.lock")
    second = ProfileLock(tmp_path / "p.lock")
    first.acquire()
    with pytest.raises(ProfileLockedError):
        second.acquire()
    first.release()
    second.acquire()
    assert second.held
    second.release()


def test_run_bounded_timeout() -> None:
    async def scenario() -> None:
        with pytest.raises(OperationTimeoutError):
            await run_bounded(asyncio.sleep(5), timeout_s=0.05)

    asyncio.run(scenario())


def test_run_bounded_cancel() -> None:
    async def scenario() -> None:
        token = CancelToken()
        asyncio.get_running_loop().call_later(0.05, token.cancel)
        with pytest.raises(OperationCancelledError):
            await run_bounded(asyncio.sleep(5), timeout_s=5, cancel=token)

    asyncio.run(scenario())


def test_run_bounded_returns_result() -> None:
    async def value() -> int:
        return 7

    assert asyncio.run(run_bounded(value(), timeout_s=1)) == 7


def test_write_atomic_leaves_no_temp(tmp_path: Path) -> None:
    dest = tmp_path / "sub" / "a.png"
    write_atomic(dest, b"data")
    assert dest.read_bytes() == b"data"
    assert [p.name for p in dest.parent.iterdir()] == ["a.png"]
