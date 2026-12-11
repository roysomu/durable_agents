import os
import signal
import sys
import threading

from workflow import wfr


def main() -> None:
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        print(f"[PID={os.getpid()}] Received signal {signum}, shutting down...", flush=True)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    wfr.start()
    print(
        f"[PID={os.getpid()}] Partner Review Worker connected to Diagrid. "
        "Waiting for workflow runs...",
        flush=True,
    )

    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=1.0)
    finally:
        wfr.shutdown()
        print(f"[PID={os.getpid()}] Worker stopped.", flush=True)


if __name__ == "__main__":
    main()
