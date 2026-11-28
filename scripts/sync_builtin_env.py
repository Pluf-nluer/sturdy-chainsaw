# SPDX-License-Identifier: AGPL-3.0-only
"""Persist only missing integration credentials after confirmed native provisioning."""
import os
from pathlib import Path
from env_files import read_env, write_lines, literal_value


def sync(root, mode="integration"):
    if os.environ.get('CXTRA_BUILTIN_DATA_ACK')!='CREATE_BUILTIN_DATA':raise ValueError('Active dataset acknowledgement is required.')
    path=root/'.env';current={k:literal_value(v) for k,v in read_env(path).items()};sample={k:literal_value(v) for k,v in read_env(root/'.env.fuzcake').items()}
    if mode == 'dashboard':
        from urllib.parse import urlsplit
        value = os.environ.get('CXTRA_DASHBOARD_URL', '')
        parsed = urlsplit(value)
        if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or not parsed.port or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path != '/dashboard/':
            raise ValueError('Expected the assigned loopback Dashboard URL.')
        updates = {'SALEOR_DASHBOARD_URL': value}
        old_origin = (current.get('SALEOR_DASHBOARD_URL') or '').removesuffix('/dashboard/')
        if not current.get('SALEOR_PUBLIC_URL') or current['SALEOR_PUBLIC_URL'] == old_origin:
            updates['SALEOR_PUBLIC_URL'] = value.removesuffix('/dashboard/')
        lines = path.read_text().splitlines()
        for key, replacement in updates.items():
            lines = [line for line in lines if line.split('=',1)[0].strip() != key]
            lines.append(key+'='+replacement)
        write_lines(path, lines)
        return len(updates)
    if mode != 'integration': raise ValueError('Unknown builtin synchronization mode.')
    updates={}
    for key,source in (('SALEOR_APP_TOKEN','BUILTIN_CATALOG_APP_TOKEN'),('SALEOR_ORDERS_APP_TOKEN','BUILTIN_ORDERS_APP_TOKEN')):
        effective=os.environ.get(key,'')
        if effective and effective!=current.get(key,''):raise ValueError('Runtime app token differs from .env; resolve shell overrides before seeding.')
        if current.get(key):continue
        value=sample.get(source,'')
        if len(value)!=30 or not value.isascii() or not value.isalnum():raise ValueError('Invalid sample app token; run init.')
        updates[key]=value
    # Older callers without the new optional bootstrap token remain compatible.
    effective_shipping=os.environ.get('SALEOR_SHIPPING_APP_TOKEN','')
    if effective_shipping and effective_shipping!=current.get('SALEOR_SHIPPING_APP_TOKEN',''):raise ValueError('Runtime shipping token differs from .env; resolve shell overrides.')
    shipping=sample.get('BUILTIN_SHIPPING_APP_TOKEN','')
    if shipping and not current.get('SALEOR_SHIPPING_APP_TOKEN'):
        if len(shipping)!=30 or not shipping.isascii() or not shipping.isalnum():raise ValueError('Invalid shipping app token; run init.')
        updates['SALEOR_SHIPPING_APP_TOKEN']=shipping
    lines=path.read_text().splitlines()
    for key,value in updates.items():
        found=False
        for index,line in enumerate(lines):
            if line.split('=',1)[0].strip()==key:lines[index]=key+'='+value;found=True
        if not found:lines.append(key+'='+value)
    if updates:write_lines(path,lines)
    return len(updates)


if __name__=='__main__':
    try:
        import sys
        count=sync(Path('/workspace'), sys.argv[1] if len(sys.argv)>1 else 'integration')
    except (ValueError,OSError):raise SystemExit('Sample integration synchronization failed; credentials were not printed.') from None
    print(f'Sample integration configuration ready; missing keys filled: {count}. Existing values were preserved.')
