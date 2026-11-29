#!/usr/bin/env python3
"""Extract the owner's existing verified English ROM privately; never publish it."""
import hashlib
from pathlib import Path
import sys
import zipfile

if len(sys.argv) != 3:
    raise SystemExit("Usage: extract-verified-rom.py OWNER-v1.0.2.apk OUTPUT.nds")
apk, output = map(Path, sys.argv[1:])
if output.exists():
    raise SystemExit("Refusing to overwrite existing output")
expected = "3b3f91fe0e4cc323ea73a1d6242fa04b255d98c4e44971594624bad919713a7b"
name = "assets/bundled/pokemon_white2.nds"
created = False
try:
    with zipfile.ZipFile(apk) as source:
        if source.getinfo(name).file_size != 536870912:
            raise ValueError("Incorrect ROM size")
        with source.open(name) as stream, output.open("xb") as dest:
            created = True
            digest = hashlib.sha256()
            header = stream.read(16)
            if header[:10] != b"POKEMON W2" or header[12:16] != b"IRDO":
                raise ValueError("Wrong game image")
            digest.update(header)
            dest.write(header)
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                dest.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("ROM hash mismatch")
except BaseException:
    if created:
        output.unlink(missing_ok=True)
    raise
print("Verified owner-supplied English White 2 ROM.")
