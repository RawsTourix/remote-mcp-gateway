"""One local provider process owns all handles and all child processes."""

import asyncio
from collections import deque
import json
import os
from pathlib import Path
import secrets
import sys
import time


class Job:
    def __init__(self, process):
        self.process = process
        self.started = time.monotonic()
        self.deadline = self.started + 60
        self.ended = self.reason = None
        self.lines = deque(maxlen=64)
        self.count = 0
        self.inputs = 0
        self.reader = asyncio.create_task(self._collect())

    async def _collect(self):
        async for line in self.process.stdout:
            self.count += 1
            self.lines.append(line.decode("ascii").rstrip())

        await self.process.wait()
        self.ended = time.monotonic()

    def state(self):
        code = self.process.returncode
        status = "running"
        if self.ended is not None:
            status = self.reason or ("succeeded" if code == 0 else "failed")
        elif self.reader.done():
            status = "unknown"
        result = dict(state=status, duration_ms=int(((self.ended or time.monotonic()) - self.started) * 1000))
        if code is not None:
            result["exit_code"] = code
        return result

    def output(self, offset):
        start = self.count - len(self.lines)
        if offset < start or offset > self.count:
            raise ValueError
        return {
            "lines": list(self.lines)[offset - start :],
            "next": self.count,
            "finished": self.ended is not None,
            **self.state(),
        }

    async def send(self, data, eof):
        if (
            self.inputs >= 256
            or len(data.encode()) > 4096
            or self.process.stdin.is_closing()
        ):
            raise ValueError
        self.inputs += 1
        self.process.stdin.write(json.dumps(data).encode() + b"\n")
        if eof:
            self.process.stdin.close()
        else:
            await self.process.stdin.drain()
        return {"accepted": self.inputs, **self.state()}

    async def close(self, reason):
        if self.process.returncode is None:
            try:
                self.process.kill()
                self.reason = reason
            except ProcessLookupError:
                pass
        self.process.stdin.close()
        await self.process.wait()
        await self.reader


class Jobs:
    def __init__(self):
        self.jobs = {}
        self.history = {}
        self.lock = asyncio.Lock()

    async def start(self, profile):
        async with self.lock:
            if profile not in ("sha256", "json") or len(self.jobs) >= 2:
                raise ValueError
            handle = "job_" + secrets.token_urlsafe(24)
            worker = Path(__file__).resolve().with_name("worker.py")
            env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-S",
                "-u",
                str(worker),
                profile,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=env,
                cwd=worker.parent,
            )
            self.jobs[handle] = Job(proc)
            return {"job": handle, **self.jobs[handle].state()}

    def get(self, handle):
        job = self.jobs[handle]
        if time.monotonic() >= job.deadline:
            raise ValueError
        return job

    def output(self, handle, offset):
        if handle in self.history:
            return dict(lines=[], finished=True, **self.history[handle])
        return self.get(handle).output(offset)

    async def stop(self, handle, reason="cancelled"):
        async with self.lock:
            job = self.jobs[handle]
            await job.close(reason)
            del self.jobs[handle]
            self.history[handle] = job.state()
            if len(self.history) > 32:
                del self.history[next(iter(self.history))]
            return {"released": True, **job.state()}

    async def expire(self, all_jobs=False):
        for handle, job in list(self.jobs.items()):
            if all_jobs or job.deadline <= time.monotonic():
                try:
                    await self.stop(handle, "cancelled" if all_jobs else "timed_out")
                except KeyError:
                    pass
