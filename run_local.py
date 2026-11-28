"""Start the Kagopita HTTPS app and optionally open OpenJev in another terminal."""

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
OPENJEV = ROOT / "openjev"
DEFAULT_IP = "192.168.1.5"


def ask_for_openjev():
    while True:
        try:
            answer = input("Start OpenJev in a separate terminal? [y/N] ").strip().lower()
        except EOFError:
            return False
        if answer in {"y", "yes"}:
            return True
        if answer in {"", "n", "no"}:
            return False
        print("Enter y or n.")


def split_herdr_pane(command):
    terminal_id = os.environ.get("HC_TERMINAL_ID")
    if not terminal_id:
        return False
    app = shutil.which("herdr-app") or Path.home() / ".local/bin/herdr-app"
    try:
        layout = json.loads(subprocess.check_output([app, "ls"], text=True, timeout=5))
        for space in layout["spaces"]:
            for tab in space["tabs"]:
                for terminal in tab["terminals"]:
                    if terminal["terminal"] == terminal_id and terminal.get("pane"):
                        args = {"pane": terminal["pane"], "direction": "right", "argv": command}
                        subprocess.run(
                            [app, "do", "pane.split", json.dumps(args)], check=True, timeout=10
                        )
                        return True
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Could not split the Herdr pane: {error}", file=sys.stderr)
    return False


def vscode_process_ancestors():
    listing = subprocess.check_output(["/bin/ps", "-ax", "-o", "pid=,ppid="], text=True, timeout=5)
    parents = dict(tuple(map(int, line.split())) for line in listing.splitlines())
    ancestors = []
    pid = os.getppid()
    while pid > 1 and pid not in ancestors:
        ancestors.append(pid)
        pid = parents.get(pid, 0)
    return ancestors


def vscode_sockets():
    for directory in Path("/tmp").glob("kagopita-vscode-*"):
        socket_path = directory / "terminal.sock"
        try:
            owner = directory.lstat()
            endpoint = socket_path.lstat()
        except OSError:
            continue
        if (stat.S_ISDIR(owner.st_mode) and not owner.st_mode & 0o077
                and owner.st_uid == endpoint.st_uid == os.getuid()
                and stat.S_ISSOCK(endpoint.st_mode)):
            yield socket_path


def split_vscode_terminal():
    request = {"root": str(ROOT), "shell_pid": os.getppid(), "ancestors": vscode_process_ancestors()}
    data = json.dumps(request).encode("utf-8")
    error = "Open Kagopita in VS Code and reload the window to activate its local terminal extension."
    for socket_path in vscode_sockets():
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(5)
            try:
                connection.connect(str(socket_path))
            except (FileNotFoundError, ConnectionRefusedError):
                continue
            connection.sendall(data)
            connection.shutdown(socket.SHUT_WR)
            with connection.makefile(encoding="utf-8") as response:
                result = json.load(response)
        if result.get("ok"):
            return
        error = result.get("error", error)
    raise RuntimeError(error)


def start_openjev():
    python = OPENJEV / ".venv/bin/python"
    if not os.access(python, os.X_OK):
        raise RuntimeError("Set up OpenJev's virtual environment using the README first.")
    if os.environ.get("TERM_PROGRAM") == "vscode" or os.environ.get("VSCODE_IPC_HOOK_CLI"):
        split_vscode_terminal()
        return
    command = [
        "/bin/bash", "-c", 'cd -- "$1" && shift && exec "$@"', "openjev",
        str(OPENJEV), "/usr/bin/env", "OPENJEV_BACKEND=mlx", "OPENJEV_MLX_CACHE_LIMIT_GB=4",
        str(python), "-m", "openjev",
    ]
    if split_herdr_pane(command):
        return
    raise RuntimeError("OpenJev split panes are available in Herdr and VS Code.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", nargs="?", default=DEFAULT_IP, help=f"Mac LAN IPv4 (default: {DEFAULT_IP})")
    args = parser.parse_args()
    try:
        if ask_for_openjev():
            try:
                start_openjev()
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                print(f"OpenJev could not start: {error}", file=sys.stderr)
    except KeyboardInterrupt:
        print()
        return 130

    os.chdir(ROOT)
    os.execvp("bash", ["bash", "scripts/mobile-https.sh", args.ip])


if __name__ == "__main__":
    sys.exit(main())
