# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Adapter errors. Messages never include handles, text, or chat history."""


class AdapterError(Exception):
    """Base adapter error."""


class AdapterDisabled(AdapterError):
    """Feature flag is off or malformed."""


class NoRegisteredIdentity(AdapterError):
    """No registered imsg identity is present."""


class NotAllowlisted(AdapterError):
    """Handle is not on the explicit allowlist."""


class SendUnknown(AdapterError):
    """A previous send may have gone out; do not resend automatically."""


class ChildTimeout(AdapterError):
    """A child process exceeded its timeout."""


class ChildFailed(AdapterError):
    """A child process failed."""
