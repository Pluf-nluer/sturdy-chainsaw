# SPDX-License-Identifier: AGPL-3.0-only
"""Initialize canonical runtime/builtin files and preserve legacy credentials."""
from pathlib import Path
import hashlib
import os
import secrets
import tempfile
from saleor_token import generate_app_token
from env_files import read_env, write_lines, literal_value

LEGACY_KEYS = {
    'DEMO_ADMIN_USERNAME': 'BUILTIN_ADMIN_USERNAME', 'DEMO_ADMIN_EMAIL': 'BUILTIN_ADMIN_EMAIL',
    'DEMO_ADMIN_DISPLAY_NAME': 'BUILTIN_ADMIN_DISPLAY_NAME', 'DEMO_ADMIN_PASSWORD': 'BUILTIN_ADMIN_PASSWORD',
    'DEMO_BUYER_PASSWORD': 'BUILTIN_CUSTOMER_PASSWORD', 'DEMO_SELLER_PASSWORD': 'BUILTIN_SELLER_PASSWORD',
    'DEMO_CATALOG_APP_TOKEN': 'BUILTIN_CATALOG_APP_TOKEN', 'DEMO_ORDERS_APP_TOKEN': 'BUILTIN_ORDERS_APP_TOKEN',
    'DEMO_SHIPPING_APP_TOKEN': 'BUILTIN_SHIPPING_APP_TOKEN',
    'LOCAL_CUSTOMER_PASSWORD': 'BUILTIN_CUSTOMER_PASSWORD',
    'LOCAL_SALEOR_ADMIN_EMAIL': 'BUILTIN_SALEOR_ADMIN_EMAIL',
    'LOCAL_SALEOR_ADMIN_PASSWORD': 'BUILTIN_SALEOR_ADMIN_PASSWORD',
    'LOCAL_SALEOR_APP_TOKEN': 'BUILTIN_CATALOG_APP_TOKEN',
}


def archive(root, path):
    if not path.exists(): return
    data = path.read_bytes()
    directory = root/'.local/config-migration'; directory.mkdir(parents=True, exist_ok=True)
    backup = directory/(path.name + '.' + hashlib.sha256(data).hexdigest()[:12] + '.backup')
    if backup.exists():
        if backup.read_bytes() != data: raise ValueError('Migration backup conflict; no source credential file was removed.')
    else:
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as stream: stream.write(data)
    path.unlink()


def migrate_builtin(root):
    target = root/'.env.fuzcake'
    existing = read_env(target) if target.exists() else {}
    additions = {}
    sources = [root/'.env.license-e2e', root/'.env.demo', root/'.env.local']
    # Canonical values win; older unified credentials win over the local fallback.
    for values in [existing] + [read_env(p) for p in sources if p.exists()]:
        mappings = dict(LEGACY_KEYS)
        if values.get('LOCAL_ADMIN_ENABLED','').strip().strip("\"'") == 'true':
            mappings.update({'LOCAL_ADMIN_'+name: 'BUILTIN_ADMIN_'+name for name in ('USERNAME','EMAIL','DISPLAY_NAME','PASSWORD')})
        for old, new in mappings.items():
            value = values.get(old, '')
            current_value=existing.get(new,'').strip().strip("\"'")
            if value and value.strip().strip("\"'") != '__GENERATE__' and current_value in ('','__GENERATE__') and new not in additions:
                additions[new] = value
    if additions:
        lines = target.read_text().splitlines() if target.exists() else []
        # No duplicate old setup keys remain active in the canonical file.
        lines = [line for line in lines if line.split('=', 1)[0].strip() not in set(LEGACY_KEYS) | set(additions)]
        lines += [key+'='+value for key, value in additions.items()]
        if target.exists(): write_lines(target, lines)
        else:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as stream: stream.write('\n'.join(lines)+'\n')
    return sources


def migrate_runtime(root):
    path = root/'.env'
    if not path.exists(): return
    values = read_env(path); lines = path.read_text().splitlines(); updates = {}
    for old in ('FRONTEND_LICENSE_HOST_PORT', 'FRONTEND_DEV_HOST_PORT'):
        if not values.get('BUILTIN_FRONTEND_HOST_PORT') and values.get(old):
            updates.setdefault('BUILTIN_FRONTEND_HOST_PORT', values[old])
    for key, value in values.items():
        if key.endswith('ALLOWED_ROLES'):
            quote=value[0] if len(value)>=2 and value[0] in ('"', "'") and value[-1]==value[0] else ''
            inner=value[1:-1] if quote else value
            updates[key]=quote+','.join('CUSTOMER' if role.strip()=='BUYER' else role.strip() for role in inner.split(','))+quote
    old_environment = 'CXTRA_ENVIRONMENT'
    new_environment = 'FUZZY_PANCAKE_ENVIRONMENT'
    if new_environment not in values and old_environment in values:
        updates[new_environment] = values[old_environment]
    obsolete = {'FRONTEND_LICENSE_HOST_PORT', 'FRONTEND_DEV_HOST_PORT', old_environment}
    lines = [line for line in lines if line.split('=',1)[0].strip() not in obsolete | set(updates)]
    lines += [key+'='+value for key,value in updates.items()]
    if lines != path.read_text().splitlines(): write_lines(path, lines)


def initialize_env(root, template_name='.env.template', filename='.env'):
    path = root/filename
    template = (root/template_name).read_text()
    existing = path.read_text() if path.exists() else ''
    current = read_env(path) if path.exists() else {}
    keys = set(current)
    additions = []; comments = []; count = 0
    for line in template.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            comments.append(line); continue
        key = line.split('=',1)[0].strip()
        replace_placeholder = '__GENERATE__' in line and current.get(key,'').strip().strip("\"'") in ('','__GENERATE__')
        if key not in keys or replace_placeholder:
            if key not in keys: additions.extend(comments)
            generated = generate_app_token() if key in ('BUILTIN_CATALOG_APP_TOKEN','BUILTIN_ORDERS_APP_TOKEN','BUILTIN_SHIPPING_APP_TOKEN') else secrets.token_hex(32)
            if key == 'ACTIVITY_ACCOUNT_NAMESPACE':
                import uuid
                generated = str(uuid.uuid4())
            replacement=line.replace('__GENERATE__',generated)
            if key in keys:
                existing='\n'.join(replacement if row.split('=',1)[0].strip()==key else row for row in existing.splitlines())+'\n'
            else:
                additions.append(replacement)
            keys.add(key);count+=1
        comments = []
    if not count: return 0
    content = (existing.rstrip()+'\n\n' if existing else '')+'\n'.join(additions)+'\n'
    if path.exists(): write_lines(path, content.splitlines())
    else:
        fd, temporary = tempfile.mkstemp(prefix='.env-', dir=root)
        try:
            with os.fdopen(fd,'w') as stream: stream.write(content)
            os.replace(temporary,path)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
    return count


def migrate_fuzcake_profile(root):
    """Preserve canonical bindings and merge only absent legacy setup keys."""
    target, legacy = root / '.env.fuzcake', root / '.env.builtin'
    if not legacy.exists():
        return
    old = read_env(legacy)
    current = read_env(target) if target.exists() else {}
    conflicts = [key for key in old if key in current and literal_value(current[key]) != literal_value(old[key])]
    if conflicts:
        raise ValueError('Fuzcake migration has conflicting bindings; reconcile the two private setup files before retrying.')
    if not target.exists():
        descriptor, temporary = tempfile.mkstemp(prefix='.fuzcake-profile-', dir=root)
        try:
            with os.fdopen(descriptor,'wb') as stream:
                stream.write(legacy.read_bytes())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary,target)
        finally:
            if os.path.exists(temporary):os.unlink(temporary)
    else:
        write_lines(target, target.read_text().splitlines() + [key+'='+value for key, value in old.items() if key not in current])
    return legacy


def initialize(root):
    prior_profile = migrate_fuzcake_profile(root)
    # Complete both target files before retiring legacy active configuration.
    migrate_runtime(root)
    legacy = migrate_builtin(root)
    count = initialize_env(root)
    count += initialize_env(root, '.env.fuzcake.template', '.env.fuzcake')
    profile=root/'.env.fuzcake'
    comments=['# Example customer email: john.atkinson@fuzcake.set; password: BUILTIN_CUSTOMER_PASSWORD.',
              '# Example seller email: rebecca.knight@fuzcake.set; password: BUILTIN_SELLER_PASSWORD.']
    text=profile.read_text();missing=[line for line in comments if line.split(';')[0] not in text]
    if missing: write_lines(profile,text.splitlines()+missing)
    if prior_profile is not None: archive(root,prior_profile)
    for path in legacy + [root/'.env.local.template',root/'.env.license-e2e.template']:
        archive(root, path)
    return count


if __name__ == '__main__':
    count = initialize(Path(__file__).resolve().parents[1])
    print(f'Builtin configuration initialized; {count} missing keys added. Existing credentials retained; legacy files archived privately.')
