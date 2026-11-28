# SPDX-License-Identifier: AGPL-3.0-only
"""Host-side Bash command contract tests. Docker is stubbed, not integration tested."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(shutil.which('bash'), 'Bash required')
class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'project with spaces'
        (self.root / 'scripts').mkdir(parents=True)
        (self.root / 'backend').mkdir()
        shutil.copy(ROOT / 'scripts/devctl.sh', self.root / 'scripts/devctl.sh')
        (self.root / '.env').write_text('COMPOSE_PROJECT_NAME=test\n')
        (self.root / '.env.fuzcake').write_text('BUILTIN_ADMIN_USERNAME=demo_admin\n')
        bindir = Path(self.tmp.name) / 'bin'
        bindir.mkdir()
        self.log = Path(self.tmp.name) / 'calls.jsonl'
        stub = bindir / 'docker'
        stub.write_text('''#!/usr/bin/env python3
import os,sys,json
with open(os.environ['CLI_TEST_LOG'],'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')
if os.environ.get('CLI_TEST_FAIL') and os.environ['CLI_TEST_FAIL'] in sys.argv: sys.exit(17)
if 'port' in sys.argv:
 if os.environ.get('CLI_TEST_ABSENT_PORT') == sys.argv[-2]: sys.exit(1)
 print('127.0.0.1:49171')
if 'local_mode' in sys.argv: print(os.environ.get('CLI_TEST_LOCAL_MODE', 'local'))
if '--services' in sys.argv: print(os.environ.get('CLI_TEST_SERVICES', 'db\\ncache\\napi\\nworker\\nfrontend-builtin\\ndashboard\\nmigrate\\nactivity-init'))
if 'ps' in sys.argv and '-q' in sys.argv:
 if 'CLI_TEST_CONTAINERS' in os.environ: print(os.environ['CLI_TEST_CONTAINERS'])
 else:
  selected=sys.argv[sys.argv.index('-q')+1:]
  services=os.environ.get('CLI_TEST_SERVICES', 'db\\ncache\\napi\\nworker\\nfrontend-builtin\\ndashboard\\nmigrate\\nactivity-init').splitlines()
  for index,name in enumerate(services):
   if name in selected: print(format(index+1,'012x'))
if 'scripts/frontend_version.py' in sys.argv: print('frontend-builtin-v1')
if 'cp' in sys.argv:
 from pathlib import Path
 Path(sys.argv[-1]).touch()
''')
        stub.chmod(0o755)
        self.env = dict(os.environ, PATH=str(bindir)+os.pathsep+os.environ['PATH'], CLI_TEST_LOG=str(self.log), CXTRA_NO_BROWSER='1')

    def run_cli(self, *args, fail=None, stdin=""):
        env = dict(self.env)
        if fail: env['CLI_TEST_FAIL'] = fail
        result = subprocess.run(['bash', str(self.root/'scripts/devctl.sh'), *args], env=env, input=stdin, capture_output=True, text=True)
        calls = [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []
        return result, calls

    def test_help_does_not_require_docker(self):
        result, calls = self.run_cli('help')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls, [])

    def test_activity_prune_is_an_explicit_storage_operation(self):
        result, calls = self.run_cli('activity-prune')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any(call[-4:] == ['python', 'manage.py', 'activity_storage', 'prune'] for call in calls))

    def test_backup_includes_sqlite_snapshot_via_backup_api(self):
        result, calls = self.run_cli('backup')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any('activity_storage' in call and 'backup' in call for call in calls))
        self.assertTrue(any('cp' in call and any(value.startswith('api:/tmp/activity-') for value in call) for call in calls))

    def test_failed_activity_reset_blocks_business_database_reset(self):
        result, calls = self.run_cli('db-clear', '--yes', fail='activity_storage')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('/ops/reset-db.sh' in call for call in calls))

    def test_bootstrap_orders_pull_before_up_and_reports_urls(self):
        result, calls = self.run_cli('bootstrap')
        self.assertEqual(result.returncode, 0, result.stderr)
        pull = next(i for i,x in enumerate(calls) if 'pull' in x)
        up = next(i for i,x in enumerate(calls) if 'up' in x)
        self.assertLess(pull,up)
        self.assertIn('http://127.0.0.1:49171/graphql/',result.stdout)
        self.assertIn(str(self.root/'backend'),calls[up])

    def test_db_clear_cannot_run_without_confirmation(self):
        result, calls = self.run_cli('db-clear')
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(any('down' in x or 'exec' in x for x in calls))

    def test_db_clear_clears_stale_task_queues_before_restarting_apps(self):
        result,calls = self.run_cli('db-clear','--yes')
        self.assertEqual(result.returncode,0,result.stderr)
        reset = next(i for i,x in enumerate(calls) if '/ops/reset-db.sh' in x)
        flush = next(i for i,x in enumerate(calls) if 'FLUSHALL' in x)
        restart = next(i for i,x in enumerate(calls) if 'up' in x and '--build' in x)
        self.assertLess(reset,flush)
        self.assertLess(flush,restart)

    def test_alias_and_unknown_service(self):
        result,calls = self.run_cli('stop','redis')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(calls[-1][-2:],['stop','cache'])
        result,calls = self.run_cli('up','unknown')
        self.assertNotEqual(result.returncode,0)

    def test_image_up_failure_is_not_masked(self):
        result,calls = self.run_cli('image','up','all',fail='up')
        self.assertEqual(result.returncode,17)
        self.assertEqual(sum('up' in x for x in calls),1)
        self.assertFalse(any('port' in x for x in calls))


    def test_database_rejection_blocks_full_stack(self):
        """An authentication preflight failure must stop before migrations start."""
        result, calls = self.run_cli('up', fail='db-check')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('--build' in call for call in calls))

    def test_destroy_requires_confirmation_and_removes_scoped_runtime(self):
        """Delete only fixed project runtime paths after Compose teardown succeeds."""
        result, calls = self.run_cli('destroy')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.root / '.env').exists())
        self.assertFalse(any('down' in call for call in calls))
        for path in ('backups', 'backend/.venv', 'backend/media'):
            (self.root / path).mkdir(parents=True)
            (self.root / path / 'sample').write_text('runtime')
        (self.root / 'source.py').write_text('source')
        result, calls = self.run_cli('destroy', '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        teardown = next(call for call in calls if 'down' in call)
        self.assertEqual(teardown[-3:], ['down', '--volumes', '--remove-orphans'])
        self.assertIn(str(self.root/'backend/compose.teardown.yaml'), teardown)
        self.assertEqual(teardown[teardown.index('--project-name')+1], 'test')
        self.assertFalse((self.root / '.env').exists())
        self.assertFalse((self.root / 'backups').exists())
        self.assertTrue((self.root / 'source.py').exists())
        self.assertFalse(any('prune' in call for call in calls))

    def test_destroy_keeps_env_if_docker_teardown_fails(self):
        """Retain target identification and local recovery files after a failure."""
        result, calls = self.run_cli('destroy', '--yes', fail='down')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.root / '.env').exists())

    def test_access_uses_container_configuration(self):
        """Read effective access settings through the backend image, without host Python."""
        result, calls = self.run_cli('access')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1][-7:], ['run', '--rm', '--no-deps', 'api', 'python', 'manage.py', 'access_info'])



    def test_demo_bootstrap_orders_integration_before_seeding(self):
        """Confirm the single dataset path without creating an extra local admin or staff user."""
        self.env['CLI_TEST_LOCAL_MODE']='restricted'
        result,calls=self.run_cli('builtin-setup','--yes')
        self.assertEqual(result.returncode,0,result.stderr)
        config=next(i for i,c in enumerate(calls) if c[-2:]==['config','--quiet'])
        pull=next(i for i,c in enumerate(calls) if 'pull' in c)
        self.assertLess(config,pull)
        self.assertIn(str(self.root/'backend/compose.builtin.yaml'),calls[config])
        setup=next(i for i,c in enumerate(calls) if c[-1]=='builtin-saleor-setup')
        sync=next(i for i,c in enumerate(calls) if c[-1]=='builtin-sync-env')
        seed=next(i for i,c in enumerate(calls) if 'seed_fuzcake_accounts' in c)
        policies=next(i for i,c in enumerate(calls) if 'seed_fuzcake_policies' in c)
        frontend=next(i for i,c in enumerate(calls) if c[-1]=='frontend-builtin' and 'up' in c)
        self.assertLess(setup,sync);self.assertLess(sync,seed)
        catalog=next(i for i,c in enumerate(calls) if 'seed_fuzcake_catalog' in c)
        showcase=next(i for i,c in enumerate(calls) if 'seed_fuzcake_showcase' in c)
        self.assertLess(seed,policies);self.assertLess(policies,catalog);self.assertLess(catalog,showcase);self.assertLess(showcase,frontend)
        self.assertIn('--wait',calls[frontend]);self.assertIn('--build',calls[frontend])
        self.assertIn('frontend-builtin: http://127.0.0.1:49171/',result.stdout)
        self.assertFalse(any(c[-1] in ('local-admin','seed-customers','seed-catalog','saleor-setup') for c in calls))
        self.assertTrue(any(c[-1]=='dashboard' and 'up' in c for c in calls))

    def test_policy_publication_failure_stops_setup_before_catalog_and_ui(self):
        result, calls = self.run_cli('fuzcake-setup', '--yes', fail='seed_fuzcake_policies')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('seed_fuzcake_catalog' in c for c in calls))
        self.assertFalse(any('up' in c and c[-1] == 'frontend-builtin' for c in calls))
        self.assertNotIn('Fuzcake setup is ready.', result.stdout)

    def test_frontend_can_start_without_reseeding_and_failure_is_not_success(self):
        result,calls=self.run_cli('frontend-builtin')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(any(c[-1]=='frontend-builtin' and 'up' in c for c in calls))
        self.assertFalse(any('builtin-dataset' in c or 'init_env.py' in c for c in calls))
        result,calls=self.run_cli('builtin-setup','--yes',fail='frontend-builtin')
        self.assertNotEqual(result.returncode,0)
        self.assertNotIn('Builtin setup is ready.',result.stdout)

    def test_urls_and_targeted_frontend_lifecycle_are_available(self):
        result,calls=self.run_cli('urls')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('frontend-builtin: http://127.0.0.1:49171/',result.stdout)
        for command in ('stop','start','restart','logs'):
            result,calls=self.run_cli(command,'frontend-builtin')
            self.assertEqual(result.returncode,0,result.stderr)
            if command in ('start','restart'):
                self.assertEqual(calls[-1],[command,'000000000005'])
                self.assertIn('frontend-builtin',calls[-2])
            else:self.assertEqual(calls[-1][-1],'frontend-builtin')

    def test_invalid_demo_compose_stops_before_pull_up_or_provisioning(self):
        """Validate the complete overlay before spending time starting the stack."""
        result,calls=self.run_cli('builtin-setup','--yes',fail='--quiet')
        self.assertEqual(result.returncode,17)
        self.assertTrue(any(c[-2:]==['config','--quiet'] for c in calls))
        self.assertFalse(any('pull' in c or 'up' in c or 'builtin-saleor-setup' in c for c in calls))
        source=(ROOT/'scripts/devctl.ps1').read_text()
        flow=source.split('function Start-FuzcakeSetup {',1)[1].split('function Show-Help',1)[0]
        self.assertLess(flow.index('Builtin-DC config --quiet'),flow.index('DC pull'))

    def test_failed_stack_prints_migration_logs_without_masking_exit(self):
        """Show one-shot job output while preserving the failed up status."""
        result, calls = self.run_cli('up', fail='--build')
        self.assertEqual(result.returncode, 17)
        self.assertTrue(any(call[-10:] == ['logs', '--no-color', '--tail', '100', 'db-check', 'migrate', 'saleor-migrate', 'activity-init', 'db', 'cache'] for call in calls))
        self.assertFalse(any('seed-catalog' in call or 'local-admin' == call[-1] for call in calls))
        self.assertFalse(any('config' in call for call in calls))

    def test_migration_logs_and_nonblocking_diagnostics(self):
        """Job names are accepted for logs without becoming lifecycle service targets."""
        result, calls = self.run_cli('logs', 'saleor-migrate')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1][-5:], ['logs', '-f', '--tail', '100', 'saleor-migrate'])
        result, calls = self.run_cli('diagnostics')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('saleor-migrate', calls[-1])
        self.assertNotIn('-f', calls[-1][calls[-1].index('logs'):])
        self.assertFalse(any('up' in call or 'run' in call for call in calls))

    def test_failed_setup_preflight_stops_demo_before_customer_and_catalog_seed(self):
        result,calls=self.run_cli('builtin-setup','--yes',fail='builtin-saleor-setup')
        self.assertEqual(result.returncode,17)
        self.assertFalse(any('builtin-dataset' in c or 'builtin-sync-env' in c for c in calls))

    def test_active_dataset_requires_confirmation_before_even_initialization(self):
        for arguments in [('builtin-setup',),('builtin-setup','--force'),('demo-bootstrap',)]:
            result,calls=self.run_cli(*arguments)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(calls,[])
        result,calls=self.run_cli('builtin-setup',stdin='USE FUZCAKE SETUP\n')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('ordinary active accounts',result.stdout)






    def test_channel_check_option_is_forwarded_without_mutation(self):
        result, calls = self.run_cli('saleor-check', '--channels')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1][-4:], ['python', 'manage.py', 'check_saleor', '--channels'])
        self.assertFalse(any('up' in c or 'prepare_demo_channel' in c for c in calls))

    def test_saleor_check_is_readonly_and_uses_effective_api_environment(self):
        result, calls = self.run_cli('saleor-check')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1][-7:], ['run', '--rm', '--no-deps', 'api', 'python', 'manage.py', 'check_saleor'])
        self.assertFalse(any('up' in call or 'saleor-setup' in call or 'seed-catalog' in call for call in calls))

    def test_notification_processing_options_are_forwarded(self):
        result,calls=self.run_cli('notifications-process','--observe')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(calls[-1][-7:],['--rm','--no-deps','api','python','manage.py','notifications_process','--observe'])

    def test_notification_processing_rejects_unknown_options(self):
        result,calls=self.run_cli('notifications-process','--unknown')
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(any('notifications_process' in call for call in calls))

    def test_failure_stops_bootstrap(self):
        result,calls = self.run_cli('bootstrap',fail='pull')
        self.assertEqual(result.returncode,17)
        self.assertFalse(any('up' in x for x in calls))

    def test_invalid_policy_stops_before_infrastructure_or_migrations(self):
        result, calls = self.run_cli('up', fail='check')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(any(c[-1] == 'api' and 'build' in c for c in calls))
        self.assertFalse(any('up' in c for c in calls))
        self.assertFalse(any(c[-1] in ('db-check', 'migrate', 'saleor-migrate') and 'run' in c for c in calls))

    def test_stop_and_down_include_optional_frontend_and_dashboard(self):
        for command in ('stop', 'down'):
            self.log.unlink(missing_ok=True)
            result, calls = self.run_cli(command)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('frontend-builtin', calls[-1])
            self.assertIn('dashboard', calls[-1])
            self.assertNotIn('--volumes', calls[-1])

    def test_start_and_restart_only_existing_runtime_not_completed_jobs(self):
        for command in ('start', 'restart'):
            self.log.unlink(missing_ok=True)
            result, calls = self.run_cli(command)
            self.assertEqual(result.returncode, 0, result.stderr)
            scope=next(call for call in calls if 'ps' in call and '-q' in call)
            self.assertIn('frontend-builtin', scope)
            self.assertIn('dashboard', scope)
            self.assertNotIn('migrate', scope)
            self.assertNotIn('activity-init', scope)
            # Compose start expands dependencies even with an explicit service
            # list. Only direct starts of resolved runtime containers avoid it.
            self.assertEqual(calls[-1],[command,*[format(index,'012x') for index in range(1,7)]])
            self.assertFalse(any('up' in c or 'run' in c for c in calls))

    def test_targeted_start_never_starts_implicit_initialization_dependencies(self):
        result,calls=self.run_cli('start','api')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(calls[-1],['start','000000000003'])
        self.assertFalse(any('compose' in call and 'start' in call for call in calls))

    def test_runtime_container_lookup_rejects_invalid_identity_without_action(self):
        self.env['CLI_TEST_CONTAINERS']='--unsafe-option'
        result,calls=self.run_cli('restart','api')
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(any(call[0]=='restart' for call in calls))

    def test_missing_target_container_does_not_create_or_start_dependencies(self):
        self.env['CLI_TEST_CONTAINERS']=''
        result,calls=self.run_cli('start','api')
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Use up',result.stderr)
        self.assertFalse(any(call[0] in ('start','restart') or 'up' in call for call in calls))

    def test_start_without_existing_containers_explains_up(self):
        self.env['CLI_TEST_SERVICES'] = ''
        result, calls = self.run_cli('start')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Use up', result.stderr)
        self.assertFalse(any('start' in c for c in calls))

    def test_lifecycle_rejects_extra_args_before_docker(self):
        for args in [('stop', 'api', 'ignored'), ('down', '--volumes'), ('destroy', '--yes', 'ignored'), ('image', 'clear', 'all', '--yes', 'ignored'), ('image','prune','--yes','ignored'), ('admin','not-saleor'), ('admin','saleor','ignored'), ('install','python','ignored'), ('venv','python','ignored'), ('saleor-check','--unknown'), ('notifications-process','--unknown'), ('unknown',)]:
            result, calls = self.run_cli(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(calls, [])

    def test_existing_frontend_can_be_managed_with_broken_selection(self):
        for args in [('stop','frontend-builtin'),('start','frontend-builtin'),('restart','frontend-builtin'),('logs','frontend-builtin'),('image','down','frontend-builtin'),('image','clear','frontend-builtin','--yes')]:
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                result,calls=self.run_cli(*args,fail='scripts/frontend_version.py')
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertFalse(any('scripts/frontend_version.py' in c for c in calls))
                self.assertTrue(any('--profile' in c and 'frontend-builtin' in c for c in calls))
                self.assertFalse(any('init_env.py' in c or 'seed_fuzcake_accounts' in c for c in calls))

    def test_image_frontend_up_uses_selection_and_propagates_failure(self):
        result,calls=self.run_cli('image','up','frontend-builtin',fail='scripts/frontend_version.py')
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(any('up' in c for c in calls))
        self.log.unlink(missing_ok=True)
        result,calls=self.run_cli('image','up','frontend-builtin')
        self.assertEqual(result.returncode,0,result.stderr)
        selected=next(i for i,c in enumerate(calls) if 'scripts/frontend_version.py' in c)
        up=next(i for i,c in enumerate(calls) if 'up' in c)
        self.assertLess(selected,up)
        self.assertIn('--profile',calls[up])

    def test_bootstrap_never_switches_existing_profile_or_seeds_fuzcake(self):
        for profile in ('false','true'):
            with self.subTest(profile=profile):
                original='COMPOSE_PROJECT_NAME=test\nFUZCAKE_ENABLED='+profile+'\nDJANGO_SECRET_KEY=operator-value\n'
                (self.root/'.env').write_text(original)
                self.log.unlink(missing_ok=True)
                result,calls=self.run_cli('bootstrap')
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual((self.root/'.env').read_text(),original)
                self.assertFalse(any('configure_fuzcake_setup.py' in c or any('seed_fuzcake_' in a for a in c) for c in calls))

    def test_api_only_and_alias_skip_both_ui_starts(self):
        for command in ('fuzcake-setup','builtin-setup'):
            with self.subTest(command=command):
                self.log.unlink(missing_ok=True)
                result,calls=self.run_cli(command,'--yes','--api-only')
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertTrue(any('seed_fuzcake_showcase' in c for c in calls))
                self.assertFalse(any('up' in c and c[-1] in ('frontend-builtin','dashboard') for c in calls))

    def test_destroy_works_with_broken_env_and_is_repeatable_after_env_removed(self):
        (self.root/'.env').write_text('COMPOSE_PROJECT_NAME="custom-project"\nBROKEN_LINE\n')
        result, calls = self.run_cli('destroy', '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        first = next(c for c in calls if 'down' in c)
        self.assertIn('custom-project', first)
        self.assertNotIn(str(self.root/'.env'), first)
        self.assertFalse((self.root/'.env').exists())
        self.log.unlink()
        result, calls = self.run_cli('destroy', '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('custom-project', next(c for c in calls if 'down' in c))

    def test_destroy_missing_env_needs_explicit_or_saved_identity(self):
        (self.root/'.env').unlink()
        result, calls = self.run_cli('destroy', '--yes')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('down' in c for c in calls))
        self.log.unlink()
        result, calls = self.run_cli('destroy', '--yes', '--project', 'existing-project')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('existing-project', next(c for c in calls if 'down' in c))

    def test_destroy_rejects_ambiguous_or_invalid_project_before_removal(self):
        for name in ('../other', 'UPPERCASE', 'project;touch unexpected'):
            result, calls = self.run_cli('destroy', '--yes', '--project', name)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue((self.root/'.env').exists())
            self.assertFalse(any('down' in c for c in calls))
        (self.root/'.env').write_text('COMPOSE_PROJECT_NAME=first\nCOMPOSE_PROJECT_NAME=second\n')
        result, calls = self.run_cli('destroy', '--yes')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('down' in c for c in calls))

    def test_destroy_retains_recovery_files_on_teardown_failure(self):
        (self.root/'backups').mkdir()
        (self.root/'backups/saved.dump').write_text('backup')
        result, calls = self.run_cli('destroy', '--yes', fail='down')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue((self.root/'.env').exists())
        self.assertTrue((self.root/'backups/saved.dump').exists())
        self.assertNotIn('Project runtime destroyed.', result.stdout)
        self.assertFalse(any('image' in c for c in calls))

    def test_destroy_does_not_force_shared_images_or_remove_upstream(self):
        result, calls = self.run_cli('destroy', '--yes', fail='rm')
        self.assertEqual(result.returncode, 0, result.stderr)
        removals = [c for c in calls if c[:2] == ['image', 'rm']]
        self.assertEqual(len(removals), 3)
        self.assertTrue(all(c[-1] in ('test-backend:local', 'test-frontend-builtin:local', 'test-frontend-license:local') for c in removals))
        self.assertFalse(any('--force' in c or '--rmi' in c or 'prune' in c for c in calls))

    def test_invalid_policy_does_not_stop_running_stack_for_migration(self):
        result, calls = self.run_cli('migrate', fail='check')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any('stop' in c or 'up' in c for c in calls))

    def test_teardown_model_covers_all_declared_runtime_volumes(self):
        import re
        def volumes(name):
            text = (ROOT/'backend'/name).read_text().split('\nvolumes:\n', 1)[1]
            return set(re.findall(r'^  ([a-z0-9-]+):', text, re.M))
        self.assertEqual(volumes('compose.yaml'), volumes('compose.teardown.yaml'))
        self.assertNotIn('env_file:', (ROOT/'backend/compose.teardown.yaml').read_text())

    def test_bootstrap_prints_one_final_url_summary(self):
        result, calls = self.run_cli('builtin-setup', '--yes')
        self.assertEqual(result.returncode, 0, result.stderr)
        for label in ('api:', 'saleor:', 'mailpit:', 'saleor-dashboard:', 'frontend-builtin:'):
            self.assertEqual(sum(line.startswith(label) for line in result.stdout.splitlines()), 1, result.stdout)
        self.assertIn('saleor-dashboard: http://127.0.0.1:49171/dashboard/', result.stdout)

    def test_absent_dashboard_reports_start_command_without_fake_url(self):
        self.env['CLI_TEST_ABSENT_PORT'] = 'dashboard'
        result, calls = self.run_cli('urls')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('saleor-dashboard: not running', result.stdout)
        self.assertNotIn('saleor-dashboard: http', result.stdout)
        self.assertFalse(any('up' in call for call in calls))

    def test_removed_setup_commands_are_rejected_before_docker(self):
        for command in ('demo-bootstrap','demo-boostrap','license-e2e-bootstrap','sample','local-admin','setup-saleor'):
            result,calls=self.run_cli(command,'--yes')
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(calls,[])

    def test_builtin_frontend_starts_dashboard_without_seeding(self):
        result,calls=self.run_cli('frontend-builtin')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(any(c[-1]=='dashboard' and 'up' in c for c in calls))
        self.assertTrue(any(c[-1]=='frontend-builtin' and 'up' in c for c in calls))
        self.assertFalse(any('seed_fuzcake_accounts' in c for c in calls))
        self.assertIn('AGPL-3.0-only',result.stdout)

if __name__=='__main__': unittest.main()
