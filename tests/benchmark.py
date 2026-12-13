"""Measure warm echo over loopback. Run with python -m tests.benchmark."""
import asyncio
from contextlib import AsyncExitStack
import sys
import time
from statistics import median

from .test_e2e import System


async def main():
    system = System()
    system.builtin = "--oauth" in sys.argv
    async with AsyncExitStack() as cleanup:
        system.addCleanup = cleanup.callback
        system.addAsyncCleanup = cleanup.push_async_callback
        await system.asyncSetUp()
        if system.builtin:
            from .issuer_client import authorize
            await authorize(system)
        await system.start()
        await system.handshake()
        await system.echo(1)
        index = iter(range(2, 2000))
        for concurrency in (1, 8):
            latencies = []

            async def request():
                then = time.perf_counter()
                await system.echo(next(index))
                latencies.append(1000 * (time.perf_counter() - then))

            start = time.perf_counter()
            for _ in range(400 // concurrency):
                await asyncio.gather(*(request() for _ in range(concurrency)))
            elapsed = time.perf_counter() - start
            print(f"concurrency={concurrency} n={len(latencies)} "
                  f"median={median(latencies):.2f}ms p95={sorted(latencies)[379]:.2f}ms "
                  f"throughput={len(latencies)/elapsed:.1f}/s")
        if sys.platform == "linux":
            import resource
            usage = resource.getrusage(resource.RUSAGE_SELF)
            print(f"client+agent peak RSS={usage.ru_maxrss} KiB "
                  f"CPU={usage.ru_utime+usage.ru_stime:.2f}s")
if __name__ == "__main__":
    asyncio.run(main())
