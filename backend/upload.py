"""Safe ZIP extraction for uploaded datasets (owner: B)."""
from __future__ import annotations

import zipfile
from pathlib import Path

MAX_FILES = 50_000
MAX_TOTAL_BYTES = 2 * 1024 ** 3  # 2 GB uncompressed


def extract_zip_safely(zip_path: str | Path, dest: str | Path) -> Path:
    """Extract a dataset ZIP into dest and return the dataset root.

    Rejects path traversal ("zip-slip"), absolute paths, too many files and
    zip bombs. If the archive holds a single top-level folder, returns that
    folder (people usually zip the folder, not its contents).
    """
    dest = Path(dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        members = z.infolist()
        if len(members) > MAX_FILES:
            raise ValueError(f"too many files ({len(members)} > {MAX_FILES})")
        if sum(m.file_size for m in members) > MAX_TOTAL_BYTES:
            raise ValueError("archive is larger than 2 GB uncompressed")
        for m in members:
            name = m.filename
            if name.startswith(("/", "\\")) or (len(name) > 1 and name[1] == ":"):
                raise ValueError(f"absolute path in archive: {name}")
            target = (dest / name).resolve()
            if target != dest and dest not in target.parents:
                raise ValueError(f"unsafe path in archive: {name}")
        z.extractall(dest)

    tops = [p for p in dest.iterdir() if p.name != "__MACOSX"]
    if len(tops) == 1 and tops[0].is_dir() and not (dest / "images").exists():
        return tops[0]
    return dest
