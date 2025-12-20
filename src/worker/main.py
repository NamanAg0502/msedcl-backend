"""Worker main process"""

import asyncio
import signal
import sys
from typing import Optional
from uuid import UUID

from src.automation.browser import BrowserManager
from src.core.config import Settings, get_settings
from src.core.database import DatabaseManager
from src.core.logging import get_logger, setup_logging
from src.worker.processor import JobProcessor
from src.worker.queue import JobQueue

logger = get_logger(__name__)


class Worker:
    """Main worker process"""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.worker_id = settings.WORKER_ID
        self.running = False
        self.current_job_id: Optional[str] = None
        self.queue: Optional[JobQueue] = None
        self.processor: Optional[JobProcessor] = None
        self.browser: Optional[BrowserManager] = None
        self.db_manager: Optional[DatabaseManager] = None
        self.log = logger
        self._shutdown_event: Optional[asyncio.Event] = None
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        """
        Initialize worker:
        1. Connect to database (job queue)
        2. Initialize database manager (for workflows)
        3. Initialize browser manager
        4. Create processor
        5. Set running = True
        """
        try:
            self.log.info(f"Starting worker {self.worker_id}")

            # Initialize shutdown event
            self._shutdown_event = asyncio.Event()

            # 1. Connect to database (job queue)
            self.queue = JobQueue(
                db_url=self.settings.DATABASE_URL,
                worker_id=self.worker_id,
            )
            await self.queue.connect()

            # 2. Initialize database manager (for workflows)
            self.db_manager = DatabaseManager()
            await self.db_manager.initialize()

            # 3. Initialize browser manager
            self.browser = BrowserManager(self.settings)
            await self.browser.start()

            # 4. Create processor
            self.processor = JobProcessor(
                queue=self.queue,
                browser_manager=self.browser,
                db_manager=self.db_manager,
                settings=self.settings,
            )

            # 5. Set running
            self.running = True

            self.log.info(f"Worker {self.worker_id} started successfully")

        except Exception as e:
            self.log.error(f"Failed to start worker: {e}", exc_info=True)
            raise

    async def stop(self) -> None:
        """
        Graceful shutdown:
        1. Set running = False and signal shutdown event
        2. Cancel background tasks
        3. Wait for current job to complete (timeout 60s)
        4. Close browser
        5. Close database manager
        6. Disconnect job queue
        """
        self.log.info(f"Stopping worker {self.worker_id}")

        # 1. Set running = False and signal shutdown
        self.running = False
        if self._shutdown_event:
            self._shutdown_event.set()

        # 2. Cancel background tasks
        for task in self._tasks:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        # 3. Wait for current job to complete (timeout 60s)
        if self.current_job_id:
            self.log.info(f"Waiting for current job {self.current_job_id} to complete")
            try:
                # Wait up to 60 seconds for job to complete
                for _ in range(60):
                    if not self.current_job_id:
                        break
                    await asyncio.sleep(1)
                else:
                    self.log.warning(
                        f"Timeout waiting for job {self.current_job_id} to complete"
                    )
            except Exception as e:
                self.log.error(f"Error waiting for job completion: {e}")

        # 4. Close browser
        if self.browser:
            try:
                await self.browser.stop()
            except Exception as e:
                self.log.error(f"Error closing browser: {e}")

        # 5. Close database manager
        if self.db_manager:
            try:
                await self.db_manager.close()
            except Exception as e:
                self.log.error(f"Error closing database manager: {e}")

        # 6. Disconnect job queue
        if self.queue:
            try:
                await self.queue.disconnect()
            except Exception as e:
                self.log.error(f"Error disconnecting from queue: {e}")

        self.log.info(f"Worker {self.worker_id} stopped")

    def request_shutdown(self) -> None:
        """Request graceful shutdown (called by signal handler)"""
        self.log.info("Shutdown requested")
        self.running = False
        if self._shutdown_event:
            self._shutdown_event.set()

    async def run(self) -> None:
        """
        Main worker loop:
        while running:
            job = await queue.claim_next()
            if job:
                await processor.process(job)
            else:
                await asyncio.sleep(poll_interval)
        """
        poll_interval = self.settings.WORKER_POLL_INTERVAL

        self.log.info(
            f"Worker {self.worker_id} started polling (interval={poll_interval}s)"
        )

        while self.running:
            try:
                # Claim next job
                job = await self.queue.claim_next()

                if job:
                    job_id = job["id"]
                    self.current_job_id = str(job_id)

                    try:
                        # Send periodic heartbeats while processing
                        heartbeat_task = asyncio.create_task(
                            self._heartbeat_loop(job_id)
                        )

                        # Process job
                        await self.processor.process(job)

                        # Cancel heartbeat
                        heartbeat_task.cancel()
                        try:
                            await heartbeat_task
                        except asyncio.CancelledError:
                            pass

                    finally:
                        self.current_job_id = None
                else:
                    # No jobs available, wait with interruptible sleep
                    try:
                        await asyncio.wait_for(
                            self._shutdown_event.wait(), timeout=poll_interval
                        )
                        # If we get here, shutdown was requested
                        break
                    except asyncio.TimeoutError:
                        # Normal timeout, continue polling
                        pass

            except asyncio.CancelledError:
                self.log.info("Worker loop cancelled")
                break
            except Exception as e:
                self.log.error(f"Error in worker loop: {e}", exc_info=True)
                # Sleep before retrying to avoid tight error loop
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(), timeout=poll_interval
                    )
                    break
                except asyncio.TimeoutError:
                    pass

    async def _heartbeat_loop(self, job_id: UUID) -> None:
        """Send periodic heartbeats for a job"""
        try:
            while self.running and self.current_job_id == str(job_id):
                # Use interruptible sleep
                try:
                    await asyncio.wait_for(self._shutdown_event.wait(), timeout=30)
                    # Shutdown requested
                    break
                except asyncio.TimeoutError:
                    pass

                if self.queue and self.running:
                    await self.queue.heartbeat(job_id)
        except asyncio.CancelledError:
            pass

    async def run_recovery(self) -> None:
        """
        Background task: recover stuck jobs every hour.
        Uses interruptible sleep so it can exit quickly on shutdown.
        """
        recovery_interval = 3600  # 1 hour

        self.log.info(
            f"Stuck job recovery started (interval={recovery_interval}s, timeout=15min)"
        )

        while self.running:
            try:
                # Use interruptible sleep
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(), timeout=recovery_interval
                    )
                    # Shutdown was requested
                    self.log.info("Recovery loop exiting due to shutdown")
                    break
                except asyncio.TimeoutError:
                    # Normal timeout, continue with recovery
                    pass

                if self.queue and self.running:
                    count = await self.queue.recover_stuck(timeout_minutes=15)
                    if count > 0:
                        self.log.info(f"Recovered {count} stuck job(s)")

            except asyncio.CancelledError:
                self.log.info("Recovery loop cancelled")
                break
            except Exception as e:
                self.log.error(f"Error in recovery loop: {e}", exc_info=True)


def setup_signal_handlers(worker: Worker, loop: asyncio.AbstractEventLoop) -> None:
    """Setup SIGTERM/SIGINT handlers for graceful shutdown"""

    def signal_handler(signum, frame):
        signal_name = signal.Signals(signum).name
        logger.info(f"Received {signal_name}, initiating graceful shutdown")
        # Use thread-safe call to request shutdown
        loop.call_soon_threadsafe(worker.request_shutdown)

    # Register handlers
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)


async def main() -> None:
    """Entry point"""
    # Setup logging
    setup_logging()

    # Get settings
    settings = get_settings()

    # Validate required settings
    if not settings.DATABASE_URL:
        logger.error("DATABASE_URL is required")
        sys.exit(1)

    # Generate worker_id if not provided
    if not settings.WORKER_ID:
        import socket
        import uuid

        hostname = socket.gethostname()
        worker_uuid = str(uuid.uuid4())[:8]
        settings.WORKER_ID = f"{hostname}-{worker_uuid}"
        logger.info(f"Generated worker_id: {settings.WORKER_ID}")

    # Create worker
    worker = Worker(settings)

    # Get event loop for signal handlers
    loop = asyncio.get_running_loop()

    # Setup signal handlers
    setup_signal_handlers(worker, loop)

    try:
        # Start worker
        await worker.start()

        # Create tasks for main loop and recovery
        main_task = asyncio.create_task(worker.run())
        recovery_task = asyncio.create_task(worker.run_recovery())
        worker._tasks = [main_task, recovery_task]

        # Wait for either task to complete (or shutdown)
        done, pending = await asyncio.wait(
            [main_task, recovery_task], return_when=asyncio.FIRST_COMPLETED
        )

        # Cancel any pending tasks
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        # Check for exceptions in completed tasks
        for task in done:
            if task.exception():
                raise task.exception()

    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt")
    except asyncio.CancelledError:
        logger.info("Main task cancelled")
    except Exception as e:
        logger.error(f"Worker error: {e}", exc_info=True)
        sys.exit(1)
    finally:
        # Ensure cleanup
        await worker.stop()


if __name__ == "__main__":
    asyncio.run(main())
