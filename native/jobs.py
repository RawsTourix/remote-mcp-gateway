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
        self.deadline = time.monotonic() + 60
        self.lines = deque(maxlen=64)
        self.count = 0
        self.inputs = 0
        self.reader = asyncio.create_task(self._collect())

    async def _collect(self):
        async for line in self.process.stdout:
            self.count += 1
            self.lines.append(line.decode("ascii").rstrip())

    def output(self, offset):
        start = self.count - len(self.lines)
        if offset < start or offset > self.count:
            raise ValueError
        return {
            "lines": list(self.lines)[offset - start :],
            "next": self.count,
            "finished": self.reader.done(),
            "exit_code": self.process.returncode,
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
        return {"accepted": self.inputs}

    async def close(self):
        self.process.stdin.close()
        if self.process.returncode is None:
            try:
                self.process.kill()
            except ProcessLookupError:
                pass
        await self.process.wait()
        await self.reader


class Jobs:
    def __init__(self):
        self.jobs = {}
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
            return {"job": handle}

    def get(self, handle):
        job = self.jobs[handle]
        if time.monotonic() >= job.deadline:
            raise ValueError
        return job

    async def stop(self, handle):
        async with self.lock:
            job = self.jobs[handle]
            await job.close()
            del self.jobs[handle]
            return {"released": True}

    async def expire(self, all_jobs=False):
        for handle, job in list(self.jobs.items()):
            if all_jobs or job.deadline <= time.monotonic():
                try:
                    await self.stop(handle)
                except KeyError:
                    pass
