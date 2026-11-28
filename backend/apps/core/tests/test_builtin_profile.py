# SPDX-License-Identifier: AGPL-3.0-only
"""Validate the actual generated Builtin profile, including cross-field policies."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[4]


class BuiltinPolicyProfileTests(SimpleTestCase):
    def test_bootstrap_and_fuzcake_use_same_backend_in_fresh_processes(self):
        """Load each generated profile through real settings, policy and public SDL."""
        code = '''
import os,sys
from pathlib import Path
root=Path(sys.argv[1]); target=Path(sys.argv[2]); mode=sys.argv[3]
sys.path[:0]=[str(root/'scripts'),str(root/'backend')]
from init_env import initialize_env
from configure_fuzcake_setup import configure_fuzcake
from env_files import read_env
# No policy inherited from the parent test process may mask a profile defect.
for key in read_env(target/'.env.template'):
    os.environ.pop(key,None)
initialize_env(target)
initialize_env(target,'.env.fuzcake.template','.env.fuzcake')
original=read_env(target/'.env')
if mode=='fuzcake':
    os.environ['FUZCAKE_SETUP_ACK']='CREATE_FUZCAKE_DATA'
    configure_fuzcake(target)
    first=(target/'.env').read_bytes()
    configure_fuzcake(target)
    assert (target/'.env').read_bytes()==first
    assert read_env(target/'.env')['DJANGO_SECRET_KEY']==original['DJANGO_SECRET_KEY']
os.environ['FUZZY_PANCAKE_ENV_FILE']=str(target/'.env')
os.environ.pop('CXTRA_ENV_FILE',None)
os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
call_command('check')
assert settings.FUZCAKE_ENABLED==(mode=='fuzcake')
assert settings.POLICY['order_governance']['held_transfer_enabled'] is False
from apps.core.schema import schema
result=schema.execute('{publicConfig{orders{codEnabled historyEnabled codInstructions}}}')
assert not result.errors,str(result.errors)
if mode=='fuzcake':
    assert settings.POLICY['warehouse']['enabled']
    assert settings.POLICY['accounts']['registration']['email_enabled']
    assert result.data['publicConfig']['orders']['codEnabled']
    assert result.data['publicConfig']['orders']['historyEnabled']
    assert result.data['publicConfig']['orders']['codInstructions'].strip()
else:
    assert not result.data['publicConfig']['orders']['codEnabled']
assert not (target/'media').exists()
'''
        for mode in ('bootstrap','fuzcake'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                target=Path(directory)
                for name in ('.env.template','.env.fuzcake.template'):
                    (target/name).write_bytes((ROOT/name).read_bytes())
                result=subprocess.run([sys.executable,'-c',code,str(ROOT),directory,mode],capture_output=True,text=True,timeout=30)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_template_configure_and_actual_policy_loader_agree(self):
        # A fresh process prevents the running test settings from masking blank
        # intake instructions or other missing cross-field dependencies.
        code = '''
import os,sys
from pathlib import Path
root=Path(sys.argv[1]); target=Path(sys.argv[2])
sys.path[:0]=[str(root/'scripts'),str(root/'backend')]
from init_env import initialize_env
from configure_builtin_setup import configure
from env_files import read_env
from apps.core.policy import load_policy
initialize_env(target)
os.environ['CXTRA_BUILTIN_ACK']='ENABLE_BUILTIN_WORKFLOWS'
configure(target)
os.environ.update(read_env(target/'.env'))
p=load_policy(root/'backend/config/modules')
assert p['grading_submissions']['enabled']
assert p['grading_submissions']['intake_instructions'].strip()
assert p['grading_submissions']['responsibility_notice'].strip()
assert p['warehouse']['enabled']
assert p['checkout']['enabled']
assert p['orders']['cod_enabled']
assert p['orders']['history_enabled']
assert p['orders']['cod_instructions'].strip()
assert not p['order_governance']['held_transfer_enabled']
import django
django.setup()
from apps.core.schema import schema
result=schema.execute('{publicConfig{orders{codEnabled historyEnabled codInstructions termsVersion}}}')
assert not result.errors, str(result.errors)
assert result.data['publicConfig']['orders']['codEnabled'] is True
assert result.data['publicConfig']['orders']['historyEnabled'] is True
assert result.data['publicConfig']['orders']['codInstructions'].strip()
original=(target/'.env').read_bytes()
configure(target)
assert (target/'.env').read_bytes()==original
'''
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target/'.env.template').write_bytes((ROOT/'.env.template').read_bytes())
            result = subprocess.run([sys.executable, '-c', code, str(ROOT), directory],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
