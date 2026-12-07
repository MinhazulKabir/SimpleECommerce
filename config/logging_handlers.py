try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None
import hashlib
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

CYCLE_HEADER_PREFIX = "# LOG_CYCLE_START="


class SevenDayPurgingFileHandler(TimedRotatingFileHandler):
    """Timed log handler that purges the log file every 7 days and starts fresh."""

    def __init__(
        self,
        filename,
        when="D",
        interval=7,
        backupCount=0,
        encoding="utf-8",
        delay=False,
        utc=False,
        atTime=None,
        errors=None,
    ):
        log_path = Path(filename)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        super().__init__(
            filename=str(log_path),
            when=when,
            interval=interval,
            backupCount=0,
            encoding=encoding,
            delay=delay,
            utc=utc,
            atTime=atTime,
            errors=errors,
        )
        self.retention_seconds = self.interval
        digest = hashlib.sha256(os.path.abspath(self.baseFilename).encode("utf-8")).hexdigest()[:16]
        self._lock_file_path = os.path.join(
            tempfile.gettempdir(), f"simpleecommerce_log_{digest}.lock"
        )
        self._ensure_cycle_initialized()

    def _acquire_process_lock(self):
        if fcntl is None:
            return None
        lock_fh = open(self._lock_file_path, "a+", encoding="utf-8")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        return lock_fh

    @staticmethod
    def _release_process_lock(lock_fh):
        if lock_fh is None or fcntl is None:
            return
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fh.close()

    def _read_cycle_start(self):
        """Read the cycle start unix timestamp from the log header or file stat."""
        if not os.path.exists(self.baseFilename):
            return None
        try:
            stat_res = os.stat(self.baseFilename)
        except FileNotFoundError:
            return None

        if stat_res.st_size == 0:
            return None

        try:
            with open(self.baseFilename, "r", encoding=self.encoding or "utf-8", errors="replace") as fh:
                first_line = fh.readline(256)
        except OSError:
            return int(stat_res.st_mtime)

        if first_line.startswith(CYCLE_HEADER_PREFIX):
            raw = first_line[len(CYCLE_HEADER_PREFIX) :].split(" ", 1)[0].strip()
            try:
                return int(raw)
            except ValueError:
                pass

        birth_time = getattr(stat_res, "st_birthtime", None)
        return int(birth_time if birth_time else stat_res.st_mtime)

    def _write_cycle_header(self, started_at):
        iso_stamp = datetime.fromtimestamp(started_at, tz=timezone.utc).isoformat()
        header = f"{CYCLE_HEADER_PREFIX}{int(started_at)} ({iso_stamp})\n"
        with open(self.baseFilename, "a", encoding=self.encoding or "utf-8") as fh:
            if os.path.getsize(self.baseFilename) == 0:
                fh.write(header)
                fh.flush()

    def _ensure_cycle_initialized(self):
        now = int(time.time())
        lock_fh = self._acquire_process_lock()
        try:
            cycle_start = self._read_cycle_start()
            if cycle_start is None:
                if not self.delay or os.path.exists(self.baseFilename):
                    if self.stream:
                        self.stream.close()
                        self.stream = None
                    self._write_cycle_header(now)
                    if not self.delay:
                        self.stream = self._open()
                self.rolloverAt = now + self.retention_seconds
                return

            if (now - cycle_start) >= self.retention_seconds:
                self._purge_and_reset_unlocked(now)
            else:
                self.rolloverAt = cycle_start + self.retention_seconds
        finally:
            self._release_process_lock(lock_fh)

    def _purge_and_reset_unlocked(self, now):
        if self.stream:
            self.stream.close()
            self.stream = None

        if os.path.exists(self.baseFilename):
            try:
                os.unlink(self.baseFilename)
            except FileNotFoundError:
                pass

        # Remove any stray rotated files if any were ever created previously.
        parent = Path(self.baseFilename).parent
        base_name = Path(self.baseFilename).name
        if parent.exists():
            for entry in parent.iterdir():
                if entry.name.startswith(base_name + ".") and entry.is_file():
                    try:
                        entry.unlink()
                    except FileNotFoundError:
                        pass

        self._write_cycle_header(now)
        self.rolloverAt = now + self.retention_seconds
        if not self.delay:
            self.stream = self._open()

    def shouldRollover(self, record):
        now = int(time.time())
        if now >= self.rolloverAt:
            if os.path.exists(self.baseFilename) and not os.path.isfile(self.baseFilename):
                self.rolloverAt = now + self.retention_seconds
                return False
            return True
        if not os.path.exists(self.baseFilename):
            return True
        return False

    def doRollover(self):
        now = int(time.time())
        lock_fh = self._acquire_process_lock()
        try:
            cycle_start = self._read_cycle_start()
            if (
                cycle_start is not None
                and os.path.exists(self.baseFilename)
                and (now - cycle_start) < self.retention_seconds
            ):
                # Another worker already purged and started the new cycle.
                if self.stream:
                    self.stream.close()
                    self.stream = None
                if not self.delay:
                    self.stream = self._open()
                self.rolloverAt = cycle_start + self.retention_seconds
                return

            self._purge_and_reset_unlocked(now)
        finally:
            self._release_process_lock(lock_fh)

    def emit(self, record):
        try:
            if self.shouldRollover(record):
                self.doRollover()
            elif self.stream and not os.path.exists(self.baseFilename):
                self.doRollover()
            logging.FileHandler.emit(self, record)
        except Exception:
            self.handleError(record)
