# SPDX-License-Identifier: AGPL-3.0-only
"""Strict private env-file reading and atomic writeback."""
import os
import tempfile

def read_env(path):
    """Read generated plain KEY=value env files; reject duplicate keys."""
    values = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, value = line.split('=',1)
        key = key.strip()
        if key in values:
            raise ValueError('Duplicate environment key: ' + key)
        values[key] = value.strip()
    return values



def write_lines(path, lines):
    """Atomically replace an env file while preserving its ownership and permissions."""
    original = path.stat()
    descriptor, temporary = tempfile.mkstemp(prefix='.env-', dir=path.parent)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8',newline='\n') as stream:
            stream.write('\n'.join(lines)+'\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, original.st_mode & 0o777)
        temporary_owner = os.stat(temporary)
        if hasattr(os,'chown') and os.geteuid() == 0 and (temporary_owner.st_uid,temporary_owner.st_gid) != (original.st_uid,original.st_gid):
            os.chown(temporary, original.st_uid, original.st_gid)
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)



def literal_value(value):
    """Unquote literal token/URL/flag values; never execute env expansion."""
    value=value.strip()
    if len(value)>=2 and value[0] in ('"', "'") and value[-1]==value[0]:
        return value[1:-1]
    return value
