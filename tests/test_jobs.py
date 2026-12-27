import threading
import time

import pytest

from kidsnet.jobs import BusyError, JobManager, UserError


def await_done(manager):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        job = manager.snapshot()["job"]
        if job and job["state"] not in {"running", "queued"}:
            return job
        time.sleep(0.01)
    raise AssertionError("Worker stuck")


def test_all_browser_work_stays_on_one_non_request_thread():
    called = []

    class Adapter:
        def __init__(self):
            called.append(threading.get_ident())
        def pump(self, ms):
            called.append(threading.get_ident())
        def execute(self, action, payload, context):
            called.append(threading.get_ident())
        def close(self):
            called.append(threading.get_ident())

    manager = JobManager(Adapter)
    try:
        manager.submit("check")
        assert await_done(manager)["state"] == "succeeded"
        manager.submit("off")
        await_done(manager)
    finally:
        manager.close()
    assert len(set(called)) == 1
    assert called[0] != threading.get_ident()


def test_continue_and_cancellation():
    class Adapter:
        def pump(self, ms):
            time.sleep(0.01)
        def execute(self, action, payload, context):
            context.confirm("Continue?", self.pump)
            context.update("Continued")
        def close(self):
            pass

    manager = JobManager(Adapter)
    try:
        job_id = manager.submit("setup")
        deadline = time.monotonic() + 2
        while not manager.snapshot()["job"]["awaiting_continue"]:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        with pytest.raises(BusyError):
            manager.submit("off")
        manager.signal(job_id, "continue")
        assert await_done(manager)["state"] == "succeeded"
        job_id = manager.submit("setup")
        manager.signal(job_id, "cancel")
        assert await_done(manager)["state"] == "cancelled"
    finally:
        manager.close()


def test_raw_errors_do_not_leak_details():
    class Adapter:
        def execute(self, *args):
            raise RuntimeError("PASSWORD=secret-cookie=private")
        def close(self):
            pass
        def pump(self, ms):
            pass

    manager = JobManager(Adapter)
    try:
        manager.submit("check")
        job = await_done(manager)
        assert job["state"] == "failed"
        assert "secret-cookie" not in job["message"]
    finally:
        manager.close()
