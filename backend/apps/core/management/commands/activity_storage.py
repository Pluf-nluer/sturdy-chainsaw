# SPDX-License-Identifier: AGPL-3.0-only
"""Initialize, prune, reset or snapshot only the dedicated activity SQLite file."""
import os
import errno
from pathlib import Path
import sqlite3
from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command
from django.db import connections, DatabaseError
from apps.activity.models import ActivityNamespace, ActivityEvent, ActivityPreference, ActivityQuota
from apps.activity.collector import prune
from apps.activity.storage import storage
from apps.core.errors import DomainError


class Command(BaseCommand):
    help = 'Manage the isolated activity database. Reset requires --yes and stopped API writers.'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['init', 'prune', 'backup', 'reset'])
        parser.add_argument('--yes', action='store_true')
        parser.add_argument('--output')

    def handle(self, *args, **options):
        action = options['action']
        connection = connections['activity']
        path = Path(connection.settings_dict['NAME'])
        try:
            if action == 'init':
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                # Do not migrate an unrelated SQLite file or overwrite its namespace.
                if path.exists():
                    with sqlite3.connect(path) as native:
                        tables = {row[0] for row in native.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        if tables - {'sqlite_sequence', 'django_migrations'} - {m._meta.db_table for m in (ActivityNamespace, ActivityEvent, ActivityPreference, ActivityQuota)}:
                            raise CommandError('Activity file contains unrelated tables; initialization rejected.')
                        if 'activity_activitynamespace' in tables:
                            row = native.execute('SELECT value FROM activity_activitynamespace WHERE id=1').fetchone()
                            if row and row[0].replace('-', '') != settings.ACTIVITY_ACCOUNT_NAMESPACE.hex:
                                raise CommandError('Activity namespace mismatch. Restore the matching file/configuration; do not overwrite it.')
                        mode = native.execute('PRAGMA journal_mode').fetchone()[0]
                        if mode != 'delete':
                            raise CommandError('This activity implementation requires DELETE journal mode; stop writers and review the file.')
                previous = os.umask(0o077)
                try:
                    call_command('migrate', 'activity', database='activity', interactive=False, verbosity=0)
                finally:
                    os.umask(previous)
                os.chmod(path, 0o600)
                ActivityNamespace.objects.get_or_create(pk=1, defaults={'value': settings.ACTIVITY_ACCOUNT_NAMESPACE})
                with storage():
                    pass
            elif action == 'prune':
                self.stdout.write(f'Expired activity events removed: {prune()}.')
            elif action == 'reset':
                if not options['yes']:
                    raise CommandError('Activity reset deletes all activity and consent. Stop API writers and pass --yes.')
                with storage(write=True):
                    ActivityEvent.objects.all().delete()
                    ActivityPreference.objects.all().delete()
                    ActivityQuota.objects.all().delete()
            else:
                if not options['output']:
                    raise CommandError('Backup requires --output to a new private file.')
                output = Path(options['output'])
                if output.exists() or output.resolve() == path.resolve():
                    raise CommandError('Backup output must be a new file separate from the live database.')
                with storage():
                    connection.ensure_connection()
                    # SQLite backup API includes a consistent source snapshot.
                    descriptor = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    os.close(descriptor)
                    try:
                        with sqlite3.connect(output) as destination:
                            connection.connection.backup(destination, pages=100, sleep=0.05)
                    except Exception:
                        output.unlink(missing_ok=True)
                        raise
            self.stdout.write('Activity storage operation completed. No event payload was printed.')
        except DomainError as error:
            raise CommandError(f'Activity storage validation failed ({error.code.value}). Check schema and namespace; no payload was printed.') from None
        except (sqlite3.Error, DatabaseError) as error:
            native = error if isinstance(error, sqlite3.Error) else error.__cause__
            code = getattr(native, 'sqlite_errorname', 'DATABASE_ERROR')
            raise CommandError(f'Activity SQLite operation failed ({code}). Check directory/file permissions and available storage; no payload was printed.') from None
        except OSError as error:
            code = errno.errorcode.get(error.errno, 'OS_ERROR')
            raise CommandError(f'Activity file operation failed ({code}). Check volume ownership, permissions and available storage; no payload was printed.') from None
