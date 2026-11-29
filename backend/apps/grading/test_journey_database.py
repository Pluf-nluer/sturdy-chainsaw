# SPDX-License-Identifier: AGPL-3.0-only
"""PostgreSQL command serialization and migrations that preserve legacy grading data."""
from concurrent.futures import ThreadPoolExecutor
import threading
import uuid
from unittest import skipUnless

from django.contrib.auth.models import Permission
from django.db import connection, connections, close_old_connections
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from . import journey as j
from .models import Submission, GradeSubmitJourney as Journey, GradeSubmitCommand as Command, GradeSubmitEvent as Event
from .test_journey import JourneyFixture


@skipUnless(connection.vendor=='postgresql','PostgreSQL row locks are required.')
class GradeSubmitConcurrencyTests(JourneyFixture,TransactionTestCase):
    def setUp(self):
        self.setUpTestData();super().setUp()
        self.second_operator=User.objects.create_user('second_grade_operator','second-grade@example.test',None,display_name='Second operator',role='ADMIN')
        self.second_operator.user_permissions.add(*Permission.objects.filter(content_type__app_label='grading',codename__in=['manage_grading_journeys','view_grading_journeys']))

    def values(self,user=None,nonce=None):
        user=user or self.operator
        preview=j.preview(self.req(user),'SUBMISSION',self.ids[0],'REQUEST_RECEIVED')
        return dict(scope_kind='SUBMISSION',scope_id=self.ids[0],milestone='REQUEST_RECEIVED',preview_digest=preview['preview_digest'],
            client_reference=nonce or uuid.uuid4(),occurred_at=timezone.now(),operations_confirmed=True,evidence_reference=uuid.uuid4(),
            public_message='Actual request received and checked.')

    def race(self,commands):
        barrier=threading.Barrier(len(commands))
        def run(user,values):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                result=j.record(self.req(user),**values)
                return ('OK',result['recorded'])
            except DomainError as error:return ('ERROR',error.code)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=len(commands)) as pool:
            futures=[pool.submit(run,user,values) for user,values in commands]
            return [future.result(timeout=30) for future in futures]

    def test_two_operators_cannot_both_apply_the_same_source_revision(self):
        values=self.values();other=self.values(self.second_operator)
        outcomes=self.race([(self.operator,values),(self.second_operator,other)])
        self.assertEqual(outcomes.count(('OK',True)),1,outcomes)
        self.assertEqual(outcomes.count(('ERROR',ErrorCode.CONFLICT)),1,outcomes)
        self.assertEqual((Command.objects.count(),Event.objects.count(),Journey.objects.count()),(1,1,1))

    def test_same_nonce_has_one_command_and_one_replay_on_separate_connections(self):
        values=self.values(nonce=uuid.uuid4())
        outcomes=self.race([(self.operator,values),(self.operator,values)])
        self.assertCountEqual(outcomes,[('OK',True),('OK',False)])
        self.assertEqual((Command.objects.count(),Event.objects.count()),(1,1))

    def test_stale_batch_preview_cannot_write_after_a_source_transition(self):
        self.initial()
        before=j.preview(self.req(),'OUTBOUND_BATCH',self.batch['id'],'PREPARING_DEPARTURE')
        self.batch=self.dispatch(self.batch)
        previous=list(Journey.objects.order_by('pk').values_list('revision',flat=True))
        self.error(ErrorCode.CONFLICT,self.milestone,'PREPARING_DEPARTURE','OUTBOUND_BATCH',self.batch['id'],preview_digest=before['preview_digest'])
        self.assertEqual(list(Journey.objects.order_by('pk').values_list('revision',flat=True)),previous)


class GradeSubmitMigrationTests(JourneyFixture,TransactionTestCase):
    def setUp(self):
        self.setUpTestData();super().setUp()

    def test_forward_keeps_legacy_rows_without_fake_history_and_reverse_keeps_new_audit(self):
        before=list(Submission.objects.order_by('pk').values_list('id','owner_id','status','revision','cards','package_snapshot','policy_snapshot'))
        executor=MigrationExecutor(connection);latest=executor.loader.graph.leaf_nodes()
        old=[('grading','0011_gradingreturnbatch_gradingreturnbatchevent_and_more')]
        try:
            executor.migrate(old)
            MigrationExecutor(connection).migrate(latest)
            after=list(Submission.objects.order_by('pk').values_list('id','owner_id','status','revision','cards','package_snapshot','policy_snapshot'))
            self.assertEqual(after,before)
            self.assertFalse(Journey.objects.exists());self.assertFalse(Command.objects.exists());self.assertFalse(Event.objects.exists())
            self.milestone('REQUEST_RECEIVED')
            with self.assertRaisesRegex(RuntimeError,'Keep GradeSubmit history'):
                MigrationExecutor(connection).migrate(old)
            self.assertEqual((Journey.objects.count(),Command.objects.count(),Event.objects.count()),(1,1,1))
        finally:
            MigrationExecutor(connection).migrate(latest)
