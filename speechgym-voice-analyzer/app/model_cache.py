"""Bounded, atomic model downloads: never expose a partial checkpoint."""
import os
from pathlib import Path
import tempfile
import time
from urllib.request import urlopen


def download_checkpoint(url: str, destination: Path, timeout_sec: float) -> None:
    if destination.is_file() and destination.stat().st_size > 0:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(1.0, timeout_sec)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix='.partial', delete=False) as output:
            temporary = Path(output.name)
            with urlopen(url, timeout=min(30.0, max(1.0, timeout_sec))) as response:
                expected = int(response.headers.get('Content-Length') or 0)
                received = 0
                while True:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('WavLM download deadline exceeded; retry voice analysis later.')
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                    received += len(chunk)
                if not received or (expected and received != expected):
                    raise OSError('WavLM download is incomplete; retry voice analysis later.')
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
