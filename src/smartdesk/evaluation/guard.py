"""Only pinned, explicitly approved evaluation datasets are used (Owner decision, 2026-11-05).

`evaluation/approved-datasets.yaml` lists every dataset the evaluation tools may use, each with its
SHA-256 and the uses it's approved for. `require_approved` is called before a tool reads a dataset's
questions. It accepts a file only when:

- it is `evaluation/<name>` for a listed name, so a copy elsewhere is refused;
- its content has the pinned hash, so any edit is refused until the manifest is updated on purpose;
- its `meta.version` equals the manifest's `version` (none on either side for unversioned sets);
- the manifest approves it for this use;
- for `judge` and `publish`, its reference facts also match their pin: the file, `meta.version` and
  SHA-256 under `references` (D-31). The tools then judge or publish only Owner-approved entries.

**The frozen held-out set is never read.** It is refused by its name before anything is opened, and
a candidate whose content has the frozen hash is refused whatever its name. No check here opens
`heldout-set.yaml` itself: only the test suite does, to confirm the frozen hash. The manifest can't
list it (`load_manifest` refuses that), so using it for the final comparison needs a deliberate code
change. Refusals name the file and the reason, never a question.
"""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

ROOT = Path(__file__).resolve().parents[3]
EVALUATION = ROOT / "evaluation"
MANIFEST = EVALUATION / "approved-datasets.yaml"
HELDOUT_NAME = "heldout-set.yaml"
FROZEN_SHA256 = "2b252203da43775b6469f16fdbd80ff9c2b55b2f67e7eaa778d4a12194486afb"

# evaluate: run it or score saved runs offline; judge: paid judge calls; publish: LangSmith upload.
Use = Literal["evaluate", "judge", "publish"]
USES: tuple[Use, ...] = ("evaluate", "judge", "publish")


class DatasetRefused(Exception):
    """A dataset that isn't pinned and approved for this use was about to be used."""


@dataclass(frozen=True)
class Approval:
    name: str
    sha256: str
    version: str | None
    uses: frozenset[str]
    references: "ReferencePin | None" = None


@dataclass(frozen=True)
class ReferencePin:
    file: str
    version: str
    sha256: str


def text_sha256(path: Path) -> str:
    """The file's hash with LF line endings, as `tests/test_evaluation_sets.py` computes it."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_manifest(path: Path | None = None) -> dict[str, Approval]:
    """The approved datasets by file name. Refuses a manifest that lists the held-out set."""
    data = yaml.safe_load((path or MANIFEST).read_text(encoding="utf-8"))
    approvals: dict[str, Approval] = {}
    for name, entry in (data.get("datasets") or {}).items():
        uses = frozenset(entry.get("uses") or ())
        if name == HELDOUT_NAME or entry.get("sha256") == FROZEN_SHA256:
            raise DatasetRefused("The approved-datasets manifest must never list the held-out set.")
        if not uses <= set(USES) or Path(name).name != name:
            raise DatasetRefused(f"The approved-datasets manifest has an invalid entry: {name}.")
        version = entry.get("version")
        pin = entry.get("references")
        references = None
        if pin is not None:
            if Path(str(pin["file"])).name != pin["file"] or pin["file"] == HELDOUT_NAME:
                raise DatasetRefused(f"Invalid references entry in the manifest: {name}.")
            references = ReferencePin(str(pin["file"]), str(pin["version"]), str(pin["sha256"]))
        approvals[name] = Approval(
            name, str(entry["sha256"]), version and str(version), uses, references
        )
    return approvals


def _require_pinned_references(approval: Approval) -> None:
    pin = approval.references
    if pin is None:
        raise DatasetRefused(f"{approval.name} has no pinned reference facts for judging.")
    path = EVALUATION / pin.file
    if not path.is_file() or text_sha256(path) != pin.sha256:
        raise DatasetRefused(
            f"{pin.file} doesn't match the reference checksum approved for {approval.name}."
        )
    meta = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("meta") or {}
    if str(meta.get("version")) != pin.version:
        raise DatasetRefused(
            f"{pin.file} is version {meta.get('version')}, not the approved {pin.version}."
        )


DEFAULT_REFERENCES = "reference-facts.yaml"


def reference_file(set_path: Path) -> Path:
    """The reference facts for a dataset (D-32): the file its approval pins, otherwise the
    development references. Judging and upload are refused anyway unless the pin matches
    (`require_approved`), so a dataset is never judged against another dataset's references."""
    approval = load_manifest().get(Path(str(set_path).replace("\\", "/")).name)
    pinned = approval.references if approval else None
    return EVALUATION / (pinned.file if pinned else DEFAULT_REFERENCES)


def _same_file(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def require_approved(set_path: Path, use: Use) -> None:
    """Raise `DatasetRefused` unless `set_path` is a pinned dataset approved for `use`. A relative
    path is read from the repository root, where the tools run."""
    path = Path(str(set_path).replace("\\", "/"))
    if path.name == HELDOUT_NAME:  # checked before anything is opened
        raise DatasetRefused(f"{HELDOUT_NAME} is the frozen held-out set; it is never used here.")
    approval = load_manifest().get(path.name)
    if approval is None:
        raise DatasetRefused(f"{path.name} isn't an approved evaluation dataset.")
    candidate = path if path.is_absolute() else ROOT / path
    if not _same_file(candidate, EVALUATION / path.name):
        raise DatasetRefused(f"{path.name} is only approved at evaluation/{path.name}.")
    if not candidate.is_file():
        raise DatasetRefused(f"evaluation/{path.name} doesn't exist.")
    digest = text_sha256(candidate)
    if digest == FROZEN_SHA256:
        raise DatasetRefused(f"{path.name} has the content of the frozen held-out set.")
    if digest != approval.sha256:
        raise DatasetRefused(
            f"{path.name} doesn't match its approved checksum: it changed since it was approved."
        )
    meta = (yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}).get("meta") or {}
    version = meta.get("version")
    if (version and str(version)) != approval.version:
        raise DatasetRefused(
            f"{path.name} is version {version}, not the approved {approval.version}."
        )
    if use not in approval.uses:
        allowed = ", ".join(sorted(approval.uses))
        raise DatasetRefused(f"{path.name} is approved for {allowed} only, not {use}.")
    if use in ("judge", "publish"):
        _require_pinned_references(approval)
