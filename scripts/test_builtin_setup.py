# SPDX-License-Identifier: AGPL-3.0-only
"""Sample-secret initialization and non-destructive deployment integration synchronization."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from init_env import initialize_env, migrate_builtin
from env_files import read_env
from sync_builtin_env import sync


@unittest.skipUnless(shutil.which('docker'), 'Docker Compose required for model resolution')
class ActiveDemoComposeModelTests(unittest.TestCase):
    """Resolve the real multi-file model without starting containers or reading operator secrets."""

    def test_teardown_model_resolves_without_any_runtime_env(self):
        source = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); backend = root/'backend'; backend.mkdir()
            shutil.copyfile(source/'backend/compose.teardown.yaml', backend/'compose.teardown.yaml')
            shutil.copyfile(source/'.env.template', root/'.env.template')
            args = ['docker','compose','--project-directory',str(backend),
                    '--env-file',str(root/'.env.template'),'--project-name','isolated-teardown',
                    '-f',str(backend/'compose.teardown.yaml'),'config','--format','json']
            result = subprocess.run(args, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            model = json.loads(result.stdout)
            self.assertEqual(set(model['volumes']), {'postgres-data','cache-data','cxtra-media','saleor-media','cxtra-activity'})
            self.assertTrue(all(v['name'].startswith('isolated-teardown_') for v in model['volumes'].values()))
            self.assertNotIn('env_file', model['services']['teardown'])

    def test_overlay_resolves_cross_file_inheritance(self):
        source=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);backend=root/'backend';backend.mkdir()
            for name in ('compose.yaml','compose.builtin.yaml'):
                shutil.copyfile(source/'backend'/name,backend/name)
            for name in ('.env','.env.fuzcake'):
                shutil.copyfile(source/(name+'.template'),root/name)
            shutil.copytree(source/'frontend-builtin',root/'frontend-builtin',
                            ignore=shutil.ignore_patterns('node_modules','dist','.env*'))
            args=['docker','compose','--project-directory',str(backend),
                  '--env-file',str(root/'.env'),'--env-file',str(root/'.env.fuzcake'),
                  '-f',str(backend/'compose.yaml'),'-f',str(backend/'compose.builtin.yaml'),
                  '--profile','frontend-builtin','config','--format','json']
            environment={key:value for key,value in os.environ.items()
                         if key in ('PATH','SYSTEMROOT','SystemRoot','HOME','USERPROFILE','DOCKER_CONFIG')}
            result=subprocess.run(args,capture_output=True,text=True,env=environment,timeout=60)
            self.assertEqual(result.returncode,0,result.stderr)
            services=json.loads(result.stdout)['services']
            job=services['builtin-saleor-setup'];runtime=services['saleor']
            self.assertNotIn('extends',job)
            self.assertEqual(job['image'],runtime['image'])
            for key in ('DEBUG','SECRET_KEY','DATABASE_URL','ALLOWED_CLIENT_HOSTS','PUBLIC_URL'):
                self.assertEqual(job['environment'][key],runtime['environment'][key],key)
            self.assertEqual(job['command'][:3],['python','manage.py','shell'])
            self.assertEqual(job['healthcheck']['test'],['NONE'])
            frontend=services['frontend-builtin']
            self.assertEqual(frontend['ports'][0]['host_ip'],'127.0.0.1')
            self.assertEqual(frontend['ports'][0]['target'],8080)
            self.assertNotIn('env_file',frontend)
            self.assertNotIn('environment',frontend)


class ActiveDemoEnvironmentTests(unittest.TestCase):
    def fixture(self,directory):
        root=Path(directory)
        (root/'.env').write_text('FUZZY_PANCAKE_ENVIRONMENT=production\nDJANGO_DEBUG=false\nNGROK_ENDPOINT=https://public.example.test\nSALEOR_APP_TOKEN=\nSALEOR_ORDERS_APP_TOKEN=\nKEEP=unchanged\n')
        (root/'.env.fuzcake').write_text('BUILTIN_CATALOG_APP_TOKEN='+('a'*30)+'\nBUILTIN_ORDERS_APP_TOKEN='+('b'*30)+'\n')
        return root

    def test_new_tokens_are_valid_independent_and_stable_and_legacy_buyer_password_survives(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'.env.fuzcake.template').write_text('BUILTIN_CATALOG_APP_TOKEN=__GENERATE__\nBUILTIN_ORDERS_APP_TOKEN=__GENERATE__\nBUILTIN_ADMIN_PASSWORD=__GENERATE__\nBUILTIN_CUSTOMER_PASSWORD=__GENERATE__\n')
            (root/'.env.local').write_text('LOCAL_CUSTOMER_PASSWORD=Existing-Buyer-Password-1234\n')
            migrate_builtin(root)
            initialize_env(root,'.env.fuzcake.template','.env.fuzcake')
            before=(root/'.env.fuzcake').read_text();values=read_env(root/'.env.fuzcake')
            self.assertEqual(len(values['BUILTIN_CATALOG_APP_TOKEN']),30);self.assertEqual(len(values['BUILTIN_ORDERS_APP_TOKEN']),30)
            self.assertNotEqual(values['BUILTIN_CATALOG_APP_TOKEN'],values['BUILTIN_ORDERS_APP_TOKEN'])
            self.assertEqual(values['BUILTIN_CUSTOMER_PASSWORD'],'Existing-Buyer-Password-1234')
            initialize_env(root,'.env.fuzcake.template','.env.fuzcake');self.assertEqual((root/'.env.fuzcake').read_text(),before)

    def test_deployed_sync_requires_ack_and_only_fills_missing_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory);before=(root/'.env').read_text()
            with patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':''}),self.assertRaises(ValueError):sync(root)
            self.assertEqual((root/'.env').read_text(),before)
            with patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':'CREATE_BUILTIN_DATA','SALEOR_APP_TOKEN':'','SALEOR_ORDERS_APP_TOKEN':''}):
                self.assertEqual(sync(root),2);after=(root/'.env').read_text();self.assertEqual(sync(root),0)
            values=read_env(root/'.env');self.assertEqual(values['FUZZY_PANCAKE_ENVIRONMENT'],'production');self.assertEqual(values['DJANGO_DEBUG'],'false')
            self.assertEqual(values['NGROK_ENDPOINT'],'https://public.example.test');self.assertIn('KEEP=unchanged',after)

    def test_quoted_literal_tokens_match_runtime_without_rotation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory)
            p=root/'.env';p.write_text(p.read_text().replace('SALEOR_APP_TOKEN=', 'SALEOR_APP_TOKEN="'+('z'*30)+'"'))
            with patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':'CREATE_BUILTIN_DATA','SALEOR_APP_TOKEN':'z'*30,'SALEOR_ORDERS_APP_TOKEN':''}):
                sync(root)
            self.assertIn('SALEOR_APP_TOKEN="'+('z'*30)+'"',p.read_text())

    def test_existing_integration_token_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory);p=root/'.env';p.write_text(p.read_text().replace('SALEOR_APP_TOKEN=','SALEOR_APP_TOKEN='+('z'*30)))
            with patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':'CREATE_BUILTIN_DATA','SALEOR_APP_TOKEN':'','SALEOR_ORDERS_APP_TOKEN':''}):sync(root)
            self.assertEqual(read_env(p)['SALEOR_APP_TOKEN'],'z'*30)

    def test_shell_override_conflict_is_not_persisted(self):
        with tempfile.TemporaryDirectory() as directory:
            root=self.fixture(directory);before=(root/'.env').read_text()
            with patch.dict(os.environ,{'CXTRA_BUILTIN_DATA_ACK':'CREATE_BUILTIN_DATA','SALEOR_APP_TOKEN':'x'*30}),self.assertRaises(ValueError):sync(root)
            self.assertEqual((root/'.env').read_text(),before)

    def test_demo_password_file_is_not_loaded_by_base_runtime(self):
        root=Path(__file__).resolve().parents[1]
        base=(root/'backend/compose.yaml').read_text();sample=(root/'backend/compose.builtin.yaml').read_text()
        self.assertNotIn('.env.fuzcake',base);self.assertIn('../.env.fuzcake',sample)
        self.assertNotIn('BUILTIN_ADMIN_PASSWORD',base);self.assertNotIn('BUILTIN_CUSTOMER_PASSWORD',base)
