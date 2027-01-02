"""Run explicitly selected background jobs without starting an HTTP listener."""

import argparse
import asyncio
import signal

from ..identity import create_app


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "lanes", nargs="+", choices=("sync", "push", "delivery", "reminders")
    )
    args = parser.parse_args()
    app = create_app()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with app.router.lifespan_context(app):
        await app.state.workers.run(args.lanes, stop)


if __name__ == "__main__":
    asyncio.run(main())
