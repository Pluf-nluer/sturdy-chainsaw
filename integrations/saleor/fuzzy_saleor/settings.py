# SPDX-License-Identifier: AGPL-3.0-only
"""Use upstream settings and retain files referenced by another native object."""
from copy import deepcopy
from saleor.settings import *  # noqa: F403

FUZZY_ORIGINAL_MEDIA_STORAGE = deepcopy(STORAGES['default'])
STORAGES = deepcopy(STORAGES)
STORAGES['default'] = {'BACKEND': 'fuzzy_saleor.storage.ReferencedStorage'}

ROOT_URLCONF = 'fuzzy_saleor.urls'

INSTALLED_APPS = [*INSTALLED_APPS, 'fuzzy_saleor']
CELERY_BEAT_SCHEDULE = deepcopy(CELERY_BEAT_SCHEDULE)
CELERY_BEAT_SCHEDULE['delete-expired-checkouts']['task'] = 'fuzzy_saleor.tasks.delete_expired_checkouts'
