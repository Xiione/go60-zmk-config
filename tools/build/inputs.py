"""Hash the board's mutable devicetree dependencies and configuration files."""
import hashlib
from pathlib import Path
import shlex
import sys

config = Path("/config/config")
board, depfile = sys.argv[1], Path(sys.argv[2])
paths = {config / f"{board}.conf", config / f"{board}.keymap"}
if depfile.is_file():
    tokens = shlex.split(depfile.read_text().replace("\\\n", " "))
    paths.update(Path(token) for token in tokens if token.startswith("/config/"))
digest = hashlib.sha256()
for path in sorted(paths):
    digest.update(bytes(path) + b"\0")
    digest.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"missing")
print(digest.hexdigest())
