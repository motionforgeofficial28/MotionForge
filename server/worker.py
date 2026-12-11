"""Standalone isolated render worker. Run this in a network-disabled container."""
from __future__ import annotations

import asyncio
import logging

from .app import init_db, worker_heartbeat_loop, worker_loop


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    init_db(recover_interrupted=True)
    logging.info("MotionForge isolated render worker started")
    await asyncio.gather(worker_loop(), worker_heartbeat_loop())


if __name__ == "__main__":
    asyncio.run(main())
