"""Install the Papyrus CLI and one agent skill from this checkout or unpacked sdist."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv


def prepare_env(root: Path) -> tuple[Path, Path]:
    """Reuse only an environment owned by this installer."""
    marker = root / ".papyrus-installer"
    if root.is_symlink() or (root.exists() and not marker.is_file()):
        raise RuntimeError(f"Refusing to change an unmanaged environment at {root}")
    if not root.exists():
        root.mkdir(parents=True)
        marker.touch()
    scripts = root / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    required = (root / "pyvenv.cfg", scripts / f"python{suffix}", scripts / f"pip{suffix}")
    if not all(path.is_file() for path in required):
        venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(root)
    return scripts / f"python{suffix}", scripts / f"papyrus{suffix}"


def show_command(cli: Path) -> None:
    """Make a shortcut only when it cannot shadow an existing command."""
    if os.name != "nt" and not shutil.which("papyrus"):
        link = Path.home() / ".local" / "bin" / "papyrus"
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(cli)
        except FileExistsError:
            pass
        except OSError as exc:
            print(f"Skipping optional shortcut at {link}: {exc}", file=sys.stderr)
    found = shutil.which("papyrus")
    print(f"Installed CLI: {cli}")
    if found and os.path.samefile(found, cli):
        print("Run: papyrus doctor")
    else:
        if found:
            print(f"Preserved existing command: {found}")
        print(f"Use the installed CLI directly or add {cli.parent} to PATH.")


def install(agent: str) -> None:
    source = Path(__file__).resolve().parent
    python, cli = prepare_env(Path.home() / ".papyrus" / "venv")
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX", "PIP_USER"):
        env.pop(key, None)
    env["VIRTUAL_ENV"] = str(python.parent.parent)
    env["PATH"] = str(python.parent) + os.pathsep + env.get("PATH", os.defpath)
    # Always invoke the new entry point, even when another papyrus is on PATH.
    for command in (
        [python, "-I", "-m", "pip", "install", "--disable-pip-version-check", str(source)],
        [cli, "doctor"],
        [cli, "setup", agent, "--skill-only"],
    ):
        subprocess.run(command, env=env, cwd=python.parent, check=True)
    show_command(cli)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=("codex", "claude-code", "kimi"))
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Papyrus requires Python 3.10 or later.")
    try:
        install(args.agent)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Papyrus installation failed: {exc}\n")


if __name__ == "__main__":
    main()
