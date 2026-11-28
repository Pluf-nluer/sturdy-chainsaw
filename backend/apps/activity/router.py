# SPDX-License-Identifier: AGPL-3.0-only
"""Keep both reads/writes and migrations outside the business database."""


class ActivityRouter:
    def db_for_read(self, model, **hints):
        return 'activity' if model._meta.app_label == 'activity' else None

    def db_for_write(self, model, **hints):
        return 'activity' if model._meta.app_label == 'activity' else None

    def allow_relation(self, obj1, obj2, **hints):
        labels = {obj1._meta.app_label, obj2._meta.app_label}
        return labels == {'activity'} if 'activity' in labels else None

    def allow_migrate(self, db, app_label, **hints):
        if db == 'activity':
            return app_label == 'activity'
        return False if app_label == 'activity' else None
