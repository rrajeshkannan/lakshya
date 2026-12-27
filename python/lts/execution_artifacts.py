"""Attach human-facing context to canonical execution CSVs at publication."""
from __future__ import annotations

import csv
import json
from datetime import date
from io import StringIO
from pathlib import Path


class ExecutionArtifactContext:
    """One observation boundary and one local scheme-name lookup per ISIN.

    Names are descriptive only. Keep the original order fields and values
    untouched, including when name metadata is absent or unreadable.
    """

    def __init__(self, as_of: str, nav_dir: Path):
        self.as_of = date.fromisoformat(as_of).isoformat()
        self.nav_dir = nav_dir
        self._names: dict[str, str] = {}

    def _scheme_name(self, isin: str) -> str:
        if isin not in self._names:
            name = ""
            path = self.nav_dir / f"{isin}.json"
            # Never attach another ISIN's name, even if its file is misnamed.
            if path.name == f"{isin}.json":
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(payload, dict) and payload.get("isin") == isin:
                        metadata = payload.get("scheme_metadata")
                        if isinstance(metadata, dict):
                            raw_name = metadata.get("schemeName") or metadata.get("scheme_name")
                            if isinstance(raw_name, str):
                                name = raw_name.strip()
                except (OSError, ValueError):
                    # Optional labels never block an otherwise validated plan.
                    pass
            self._names[isin] = name
        return self._names[isin]

    def annotate(self, csv_text: str, *, name_columns: dict[str, str]) -> str:
        """Insert the date and names beside their ISINs without changing any canonical value."""
        reader = csv.DictReader(StringIO(csv_text, newline=""))
        fields = ["as_of"]
        for field in reader.fieldnames or ():
            fields.append(field)
            if field in name_columns:
                fields.append(name_columns[field])
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in reader:
            writer.writerow({
                **row,
                "as_of": self.as_of,
                **{name_field: self._scheme_name(row[isin_field])
                   for isin_field, name_field in name_columns.items()},
            })
        return output.getvalue()

    def playbook(self, csv_text: str) -> str:
        return self.annotate(csv_text, name_columns={
            "source_isin": "source_scheme_name", "target_isin": "target_scheme_name",
        })

    def funding(self, csv_text: str) -> str:
        return self.annotate(csv_text, name_columns={"isin": "scheme_name"})
