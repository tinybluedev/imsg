# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Child-process runner with a timeout on every invocation."""

from __future__ import annotations

import os
import subprocess
from typing import Mapping, Sequence

from .errors import ChildFailed, ChildTimeout


def run_imsg(
    binary: str,
    args: Sequence[str],
    timeout_secs: float,
    env: Mapping[str, str] | None = None,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    child_env = os.environ.copy()
    if env:
        child_env.update(env)
    try:
        return subprocess.run(
            [binary, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_secs,
            env=child_env,
            input=stdin_text,
        )
    except subprocess.TimeoutExpired as exc:
        raise ChildTimeout("imsg child timed out") from exc
    except OSError as exc:
        raise ChildFailed("imsg child could not start") from exc
