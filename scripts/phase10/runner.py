"""Safe subprocess boundary for Phase 10 local-stack adapters."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence


class CommandError(RuntimeError):
    def __init__(self, argv: Sequence[str], returncode: int, stdout: str, stderr: str):
        self.argv = tuple(argv)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        rendered = " ".join(str(x) for x in argv[:7])
        detail = (stderr or stdout)[-1200:]
        super().__init__(f"command failed ({returncode}): {rendered}; {detail}")


class Runner(Protocol):
    def run(self, argv: Sequence[str], *, timeout: int = 30) -> str: ...


@dataclass
class SubprocessRunner:
    cwd: Path

    def run(self, argv: Sequence[str], *, timeout: int = 30) -> str:
        try:
            result = subprocess.run(
                [str(item) for item in argv], cwd=self.cwd, text=True,
                capture_output=True, timeout=timeout, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            raise CommandError(argv, 124, stdout, stderr or f"timed out after {timeout}s") from exc
        except FileNotFoundError as exc:
            raise CommandError(argv, 127, "", str(exc)) from exc
        if result.returncode:
            raise CommandError(argv, result.returncode, result.stdout, result.stderr)
        return result.stdout.strip()
