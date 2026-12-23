# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Feature flag and allowlist parsing. Off unless the flag is exactly enabled."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

ENABLED_VALUES = frozenset({"1", "true", "yes"})


def flag_enabled(raw: str | None) -> bool:
    """Return True only for an explicit on value. Unset, off, and malformed are off."""
    if raw is None:
        return False
    return raw.strip().lower() in ENABLED_VALUES


def normalize_handle(handle: str) -> str:
    value = handle.strip()
    lower = value.lower()
    if lower.startswith("mailto:") or lower.startswith("tel:"):
        return lower
    if "@" in value:
        return "mailto:" + lower
    digits = "".join(ch for ch in value if ch.isdigit() or ch == "+")
    if digits:
        if not digits.startswith("+"):
            digits = "+" + digits
        return "tel:" + digits
    return lower


def parse_allowlist(raw: str | None) -> frozenset[str]:
    if raw is None or not raw.strip():
        return frozenset()
    items = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            items.append(normalize_handle(part))
    return frozenset(items)


@dataclass(frozen=True)
class AdapterConfig:
    enabled: bool
    allowlist: frozenset[str]
    adapter_state_dir: str | None
    imsg_state_dir: str | None
    imsg_bin: str
    timeout_secs: float
    listen_secs: int

    def allows(self, handle: str) -> bool:
        if not self.allowlist:
            return False
        return normalize_handle(handle) in self.allowlist


def load_config(env: Mapping[str, str] | None = None) -> AdapterConfig:
    src = env if env is not None else os.environ
    timeout_raw = src.get("IMSG_ADAPTER_TIMEOUT_SECS", "30")
    listen_raw = src.get("IMSG_ADAPTER_LISTEN_SECS", "2")
    try:
        timeout_secs = float(timeout_raw)
    except ValueError:
        timeout_secs = 30.0
    try:
        listen_secs = int(listen_raw)
    except ValueError:
        listen_secs = 2
    if timeout_secs <= 0:
        timeout_secs = 30.0
    if listen_secs <= 0:
        listen_secs = 2
    return AdapterConfig(
        enabled=flag_enabled(src.get("IMSG_ADAPTER_ENABLED")),
        allowlist=parse_allowlist(src.get("IMSG_ADAPTER_ALLOWLIST")),
        adapter_state_dir=src.get("IMSG_ADAPTER_STATE_DIR") or None,
        imsg_state_dir=src.get("IMSG_STATE_DIR") or None,
        imsg_bin=src.get("IMSG_BIN") or "imsg",
        timeout_secs=timeout_secs,
        listen_secs=listen_secs,
    )
