"""Formation workspace and persisted worker I/O."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pandas as pd

from core.hashing import sha256_file
from .durable_stage_output import write_csv_checkpoint


def wall_timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def log(message: str) -> None:
    print(f"[trajectory-runner] {message}", flush=True)


def input_hash(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Required checkpoint input is missing: {path}")
    return sha256_file(path)


@dataclass(frozen=True)
class FormationWorkspace:
    """Concrete paths shared by the coordinator and pickleable worker jobs."""

    project_root: Path
    output_dir: Path
    fingerprint_dir: Path
    checkpoint_index_path: Path
    log_path: Path
    manifest_path: Path
    purpose_intent_path: Path

    def detail(self, message: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{wall_timestamp()} | {message}\n")
            handle.flush()

    def purpose_inputs_sha256(self, as_of: str) -> str:
        """Read the frozen input contract from the existing atomic run manifest.

        Spawned workers must not rely on the parent's in-memory run globals.
        Hash only the stable input section, never run IDs, timestamps or status.
        """
        if not self.manifest_path.is_file():
            raise FileNotFoundError("LFS manifest is missing; prepare Purpose inputs first.")
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        inputs = manifest.get("purpose_inputs")
        if (manifest.get("as_of") != as_of or not isinstance(inputs, dict)
                or inputs.get("as_of") != as_of or inputs.get("contract_version") != 3):
            raise ValueError("LFS manifest lacks matching Purpose input provenance.")
        if inputs.get("purpose_intent_sha256") != input_hash(self.purpose_intent_path):
            raise ValueError("Purpose intent changed after input preparation.")
        material = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return sha256(material.encode("utf-8")).hexdigest()

    def write_rows(
        self,
        path: Path,
        rows: list[dict],
        *,
        stage: str | None = None,
        inputs: dict[str, str] | None = None,
        as_of: str | None = None,
    ) -> int:
        """Write a CSV atomically; stage outputs also receive a durable marker."""
        if stage is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            pd.DataFrame(rows).to_csv(temporary, index=False)
            temporary.replace(path)
            count = len(rows)
        else:
            if as_of is None:
                raise ValueError("A stage checkpoint requires an explicit observation date.")
            count = write_csv_checkpoint(path, rows, stage=stage, as_of=as_of, inputs=inputs)
        log(f"  wrote {path.relative_to(self.project_root)} ({count} rows)")
        self.detail(
            f"CHECKPOINT_WRITTEN path={path.relative_to(self.project_root)} rows={count}"
            + (f" stage={stage}" if stage else "")
        )
        return count
