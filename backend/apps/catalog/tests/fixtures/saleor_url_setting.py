# SPDX-License-Identifier: BSD-3-Clause
# Extracted unchanged from Saleor 3.23.44 saleor/settings.py.
# Copyright Saleor Commerce; see LICENSES/SALEOR_BSD_3_CLAUSE.txt.
# https://github.com/saleor/saleor/blob/3.23.44/saleor/settings.py
import os
from django.core.validators import URLValidator

def get_url_from_env(name, *, schemes=None) -> str | None:
    if name in os.environ:
        value = os.environ[name]
        message = f"{value} is an invalid value for {name}"
        URLValidator(schemes=schemes, message=message)(value)
        return value
    return None
