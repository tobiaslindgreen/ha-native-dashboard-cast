"""Run catt in an isolated child process using Home Assistant's Python."""

import asyncio
import os
import re
import sys
from pathlib import Path

import catt

CAST_TIMEOUT = 45
_URL = re.compile(r"https?://\S+", re.IGNORECASE)


class CattError(Exception):
    """The catt command could not send the webpage."""


async def cast_site(device: str, url: str) -> None:
    """Send the URL on stdin and reap catt if it times out or is cancelled."""
    env = os.environ.copy()
    # HA may install custom requirements in its config/deps directory.
    package_path = str(Path(catt.__file__).parent.parent)
    inherited_path = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        os.pathsep.join((package_path, inherited_path))
        if inherited_path
        else package_path
    )
    try:
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "catt.cli",
            "--device=" + device,
            "cast_site",
            "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
    except OSError as err:
        raise CattError("Could not start catt") from err
    try:
        async with asyncio.timeout(CAST_TIMEOUT):
            _, stderr = await child.communicate((url + "\n").encode())
    except (TimeoutError, asyncio.CancelledError) as err:
        if child.returncode is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass
        await child.wait()
        if isinstance(err, asyncio.CancelledError):
            raise
        raise CattError(f"catt timed out after {CAST_TIMEOUT} seconds") from err

    if child.returncode:
        lines = stderr.decode(errors="replace").strip().splitlines()
        detail = _URL.sub("[URL]", lines[-1])[:300] if lines else ""
        message = f"catt exited with code {child.returncode}"
        raise CattError(f"{message}: {detail}" if detail else message)
