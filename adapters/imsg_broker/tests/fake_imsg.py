#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Fake imsg executable for offline adapter tests. Not a live client."""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from pathlib import Path


def control_dir() -> Path:
    raw = os.environ.get("FAKE_IMSG_DIR")
    if not raw:
        sys.stderr.write("FAKE_IMSG_DIR missing\n")
        sys.exit(2)
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def append_jsonl(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def main() -> int:
    args = sys.argv[1:]
    root = control_dir()
    append_jsonl(root / "argv.jsonl", {"argv": args})
    sleep_s = float(os.environ.get("FAKE_IMSG_SLEEP", "0") or "0")
    if sleep_s > 0:
        time.sleep(sleep_s)
    if not args:
        sys.stderr.write("usage: fake imsg\n")
        return 2
    cmd = args[0]
    if cmd == "send":
        if len(args) < 3:
            sys.stderr.write("usage: imsg send <uri> <text>\n")
            return 2
        guid = str(uuid.uuid4())
        append_jsonl(
            root / "sends.jsonl",
            {"guid": guid, "handle": args[1], "text": args[2] if len(args) == 3 else " ".join(args[2:])},
        )
        sys.stdout.write(f"sent guid={guid} group_id=fake-group\n")
        return 0
    if cmd == "listen":
        events = load_jsonl(root / "listen.jsonl")
        for ev in events:
            kind = ev.get("kind")
            if kind == "msg":
                sys.stdout.write(
                    "[msg] {sender} ({guid}, verified=True, attachments=0): {text}\n".format(
                        sender=ev["sender"],
                        guid=ev["guid"],
                        text=ev["text"],
                    )
                )
            elif kind == "delivered":
                sys.stdout.write(
                    '[delivered] uuid=Some("{guid}") from=Some("{sender}")\n'.format(
                        guid=ev["guid"],
                        sender=ev.get("sender", "mailto:peer@example.com"),
                    )
                )
        (root / "listen.jsonl").write_text("", encoding="utf-8")
        return 0
    sys.stderr.write("unknown command\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
