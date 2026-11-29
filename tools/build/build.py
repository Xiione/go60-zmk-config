"""Run the local incremental build using a stopped, checkout-specific container."""

import argparse
import fcntl
import hashlib
import os
import signal
from pathlib import Path
import subprocess
import sys
import time


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def output(*args, **kwargs):
    return run(*args, stdout=subprocess.PIPE, **kwargs).stdout.decode().strip()


def export_keymap(root, cache):
    tool = root / "tools/zmk-layout-rs"
    names = subprocess.check_output(
        ["git", "-C", tool, "ls-files", "-co", "--exclude-standard", "-z"]
    ).split(b"\0")
    paths = [root / "config/go60.keymap", root / "export-editor-json.sh"]
    paths.extend(tool / os.fsdecode(name) for name in names if name)
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(os.fsencode(path.relative_to(root)) + b"\0")
        digest.update(
            hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"missing"
        )
    stamp = cache / "export"
    result = root / "go60-editor.json"

    def signature():
        return (
            digest.hexdigest() + " " + hashlib.sha256(result.read_bytes()).hexdigest()
        )

    if stamp.exists() and result.exists() and stamp.read_text() == signature():
        print("Editor export unchanged")
        return
    run("bash", "export-editor-json.sh")
    stamp.write_text(signature())


def build(args, root, cache):
    name = "go60-" + hashlib.sha256(os.fsencode(root)).hexdigest()[:16]
    with (root / "Dockerfile").open("rb") as dockerfile:
        image = output("docker", "build", "-q", "-", stdin=dockerfile)
    existing = output("docker", "ps", "-aq", "--filter", f"name=^/{name}$")
    if existing and (
        args.clean or output("docker", "inspect", "-f", "{{.Image}}", name) != image
    ):
        run("docker", "rm", "-f", name)
        existing = ""
    if args.clean:
        (cache / "export").unlink(missing_ok=True)
    if not existing:
        run(
            "docker",
            "create",
            "--name",
            name,
            "-v",
            f"{root}:/config",
            "--entrypoint",
            "sleep",
            image,
            "infinity",
        )
    elif output("docker", "inspect", "-f", "{{.State.Running}}", name) == "true":
        # Recover an orphaned exec after its host process was killed.
        run("docker", "stop", "-t", "1", name)
    run("docker", "start", name)
    try:
        run(
            "docker",
            "exec",
            "-e",
            "ZMK_BUILD_JOBS",
            name,
            "bash",
            "/config/tools/build/firmware.sh",
            os.environ.get("ZMK_REPOSITORY") or "moergo-sc/zmk",
            args.ref
            or os.environ.get("ZMK_REF")
            or "22d6941d055bf05f006c9d4d7088e9564d31ba3a",
            str(os.getuid()),
            str(os.getgid()),
        )
    finally:
        run("docker", "stop", "-t", "1", name, stdout=subprocess.DEVNULL)
    export_keymap(root, cache)


def interrupt(signum, frame):
    raise SystemExit(128 + signum)


def main():
    signal.signal(signal.SIGTERM, interrupt)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--clean", action="store_true", help="discard this checkout's build cache"
    )
    parser.add_argument("ref", nargs="?")
    args = parser.parse_args()
    root = Path.cwd()
    cache = Path(output("git", "rev-parse", "--git-path", "go60"))
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Another build is running in this checkout.")
        start = time.monotonic()
        build(args, root, cache)
        print(f"Build finished in {time.monotonic() - start:.1f}s")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
