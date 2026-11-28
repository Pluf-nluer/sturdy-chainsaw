# SPDX-License-Identifier: AGPL-3.0-only
"""Read the project release identifier in source and flattened container layouts."""
from pathlib import Path
import re

from django.core.exceptions import ImproperlyConfigured

PATTERN = re.compile(r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)')


def validate_version(value):
    if not isinstance(value, str) or not PATTERN.fullmatch(value):
        raise ImproperlyConfigured('SERVICE_VERSION must use three numbers such as 1.0.0.')
    return value


def software_version():
    for root in (Path(__file__).resolve().parents[1], Path(__file__).resolve().parents[2]):
        path = root / 'VERSION'
        if path.is_file():
            return validate_version(path.read_text(encoding='utf-8').strip())
    raise ImproperlyConfigured('The project VERSION file is missing from this installation.')
