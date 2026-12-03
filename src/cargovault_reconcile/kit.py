"""Fetch Control Before Scale at its Edition 1.0 commit and verify the sample data of module M07.

The tool copies no code or data from the kit. It downloads the published kit once, checks every
file of M07's sample data against the kit's own SHA256SUMS.txt and runs the two reference
calculations from there. A local checkout can be used instead with --kit or CBS_PATH; it is
accepted only if its M07 sample data is identical to the pinned commit.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import tarfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

REPOSITORY = "philipp-gandolfi/control-before-scale"
COMMIT = "90883d405226d02b1092b5f446eacdf20e240d92"
EDITION = "Edition 1.0"
SAMPLE = "03_Modules/M07_Every_Number_Has_a_Home/09_Sample_Data"
#: SHA-256 of the 222 sample-data lines of SHA256SUMS.txt at COMMIT, sorted by file name.
SAMPLE_DIGEST = "87fd5d47cfb40d1845efadb67126aa3023c290c439f536ccd7647338ffd4c210"
REQUIRED = (
    f"{SAMPLE}/generator/reference_kpis.py",
    f"{SAMPLE}/generator/reference_sqlite.py",
    f"{SAMPLE}/expected_results/kpi_expected.csv",
    f"{SAMPLE}/TradeLaneMap_MODEL.csv",
)


class KitError(RuntimeError):
    """The kit could not be fetched or does not match its published checksums."""


@dataclass(frozen=True)
class Kit:
    root: Path
    commit: str
    verified_files: int
    source: str

    @property
    def sample(self) -> Path:
        return self.root / SAMPLE


def cache_dir() -> Path:
    if os.environ.get("CARGOVAULT_RECONCILE_CACHE"):
        return Path(os.environ["CARGOVAULT_RECONCILE_CACHE"])
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path.home() / ".cache") / "cargovault-kpi-reconciliation"


def _wanted(name: str) -> bool:
    return name == "SHA256SUMS.txt" or name.startswith(SAMPLE + "/")


def _download(target: Path) -> None:
    url = f"https://codeload.github.com/{REPOSITORY}/tar.gz/{COMMIT}"
    try:
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
    except OSError as error:
        raise KitError(f"could not download the kit from {url}: {error}") from error
    partial = target.with_name(target.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            parts = PurePosixPath(member.name).parts
            if len(parts) < 2 or not member.isfile():
                continue
            name = "/".join(parts[1:])
            if ".." in parts or not _wanted(name):
                continue
            source = archive.extractfile(member)
            if source is None:
                continue
            destination = partial / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(source.read())
    shutil.rmtree(target, ignore_errors=True)
    partial.rename(target)


def sample_entries(sums: Path) -> dict[str, str]:
    """The sample-data lines of SHA256SUMS.txt: file name -> SHA-256."""
    entries: dict[str, str] = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(maxsplit=1)
        name = name.strip().lstrip("*")
        if name.startswith(SAMPLE + "/"):
            entries[name] = digest
    return entries


def entries_digest(entries: dict[str, str]) -> str:
    text = "".join(f"{digest}  {name}\n" for name, digest in sorted(entries.items()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify(root: Path) -> int:
    """Check every sample-data file against SHA256SUMS.txt; return the number of files checked."""
    sums = root / "SHA256SUMS.txt"
    if not sums.is_file():
        raise KitError(f"SHA256SUMS.txt not found in {root}")
    expected = sample_entries(sums)
    missing = [name for name in REQUIRED if name not in expected]
    if missing:
        raise KitError("SHA256SUMS.txt does not cover: " + ", ".join(missing))
    if entries_digest(expected) != SAMPLE_DIGEST:
        raise KitError(f"the M07 sample data listed in {sums} differs from {EDITION} (commit {COMMIT[:7]})")
    for name, digest in sorted(expected.items()):
        path = root / name
        if not path.is_file():
            raise KitError(f"missing in the kit: {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise KitError(f"checksum differs from SHA256SUMS.txt: {name}")
    for path in sorted((root / SAMPLE).rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            relative = path.relative_to(root).as_posix()
            if relative not in expected:
                raise KitError(f"not covered by SHA256SUMS.txt: {relative}")
    return len(expected)


def load(local: str | Path | None = None) -> Kit:
    """Return the verified kit, downloading it to the cache on first use."""
    chosen = local or os.environ.get("CBS_PATH")
    if chosen:
        root, source = Path(chosen).resolve(), "local checkout"
    else:
        root, source = cache_dir() / COMMIT, "cache"
        if not (root / "SHA256SUMS.txt").is_file():
            root.parent.mkdir(parents=True, exist_ok=True)
            _download(root)
            source = "download"
    return Kit(root, COMMIT, verify(root), source)
