# SPDX-License-Identifier: AGPL-3.0-only
"""Delegate storage operations while preserving currently referenced objects."""
from django.apps import apps
from django.conf import settings
from django.core.files.storage import Storage
from django.db.models import FileField
from django.utils.module_loading import import_string


class ReferencedStorage(Storage):
    def __init__(self):
        specification = settings.FUZZY_ORIGINAL_MEDIA_STORAGE
        self.delegate = import_string(specification['BACKEND'])(**specification.get('OPTIONS', {}))

    def __getattr__(self, name):
        return getattr(self.delegate, name)

    def _open(self, name, mode='rb'):
        return self.delegate.open(name, mode)

    def _save(self, name, content):
        return self.delegate.save(name, content)

    def exists(self, name):
        return self.delegate.exists(name)

    def url(self, name):
        return self.delegate.url(name)

    def size(self, name):
        return self.delegate.size(name)

    def get_available_name(self, name, max_length=None):
        return self.delegate.get_available_name(name, max_length)

    def delete(self, name):
        # Read the primary database. Query failure propagates to Celery so that
        # a temporary database outage never authorizes deletion.
        for model in apps.get_models():
            for field in model._meta.local_fields:
                if isinstance(field, FileField) and model._base_manager.using('default').filter(
                    **{field.name: name}
                ).exists():
                    return
        self.delegate.delete(name)

    def path(self, name):
        return self.delegate.path(name)

    def listdir(self, path):
        return self.delegate.listdir(path)

    def get_valid_name(self, name):
        return self.delegate.get_valid_name(name)

    def generate_filename(self, filename):
        return self.delegate.generate_filename(filename)

    def get_accessed_time(self, name):
        return self.delegate.get_accessed_time(name)

    def get_created_time(self, name):
        return self.delegate.get_created_time(name)

    def get_modified_time(self, name):
        return self.delegate.get_modified_time(name)
