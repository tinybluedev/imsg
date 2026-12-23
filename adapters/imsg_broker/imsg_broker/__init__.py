# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Optional off-by-default imsg transport adapter."""

from .adapter import Adapter, DisabledAdapter, IncomingEvent, SendResult, open_adapter
from .errors import (
    AdapterDisabled,
    AdapterError,
    ChildFailed,
    ChildTimeout,
    NoRegisteredIdentity,
    NotAllowlisted,
    SendUnknown,
)

__all__ = [
    "Adapter",
    "AdapterDisabled",
    "AdapterError",
    "ChildFailed",
    "ChildTimeout",
    "DisabledAdapter",
    "IncomingEvent",
    "NoRegisteredIdentity",
    "NotAllowlisted",
    "SendResult",
    "SendUnknown",
    "open_adapter",
]
