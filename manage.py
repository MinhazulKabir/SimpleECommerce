#!/usr/bin/env python3
"""Django's command-line utility for administrative tasks."""
import os
import sys
from importlib.util import find_spec
from pathlib import Path


def _ensure_project_venv():
    """Use the project's .venv when the current interpreter lacks startup deps."""
    try:
        if all(find_spec(module) is not None for module in ("django", "whitenoise")):
            return
    except (ImportError, ModuleNotFoundError):
        # A partially installed interpreter should fall back to the project env.
        pass

    venv_dir = Path(__file__).resolve().parent / ".venv"
    venv_python = venv_dir / "bin" / "python"
    if (
        venv_python.exists()
        and Path(sys.prefix).resolve() != venv_dir.resolve()
        and os.environ.get("_MANAGE_PY_REEXEC") != "1"
    ):
        os.environ["_MANAGE_PY_REEXEC"] = "1"
        os.execv(str(venv_python), [str(venv_python), *sys.argv])


def main():
    """Run administrative tasks."""
    _ensure_project_venv()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
