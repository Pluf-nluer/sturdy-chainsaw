# SPDX-License-Identifier: AGPL-3.0-only
"""Actual owner requests, admin-reported evidence and receipt confirmation from manual results."""
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.utils import timezone
from . import returns as flow, test_returns as fixture, test_manual_results as manual
from .models import Submission, GradingReturnRequest as Request, GradingReturnEvent as Event
from apps.core.errors import ErrorCode


class ManualReturnTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.GradingReturnTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(*Permission.objects.filter(content_type__app_label='grading',codename__in=['record_manual_grading_results','manage_manual_grading_returns']))
    req=fixture.GradingReturnTests.req
    raw=fixture.GradingReturnTests.raw
    confirm_intake=fixture.GradingReturnTests.confirm_intake
    proof=fixture.GradingReturnTests.proof
    dispatch_values=fixture.GradingReturnTests.dispatch_values
    dispatch=fixture.GradingReturnTests.dispatch
    error=fixture.GradingReturnTests.error
    input=manual.ManualResultTests.input
    record=manual.ManualResultTests.record
    decide=manual.ManualResultTests.decide
    ready=fixture.GradingReturnTests.ready
    def setUp(self):
        fixture.GradingReturnTests.setUp(self)
        settings.POLICY['manual_operations']['enabled']=True;settings.POLICY['grading_results']['manual_enabled']=True
    def create(self,**changes):return fixture.GradingReturnTests.create(self,mode='MANUAL',**changes)
    def progress(self,row,status,**changes):
        values=dict(mode='MANUAL',evidence_reference=uuid.uuid4(),location='Reported handover location',message='Actual parcel observation recorded by operator.')
        values.update(changes);return fixture.GradingReturnTests.progress(self,row,status,**values)
    def owner_action(self,row,status,**changes):return fixture.GradingReturnTests.owner_action(self,row,status,mode='MANUAL',**changes)
    def shipped(self):
        self.ready();row,_=self.create();row,_=self.progress(row,'PACKED');return self.progress(row,'IN_TRANSIT')[0]

    def test_actual_return_from_manual_result_through_owner_receipt(self):
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'):
            row=self.shipped();row,_=self.progress(row,'DELIVERED');row,_=self.owner_action(row,'OWNER_CONFIRMED')
        self.assertEqual(row['source'],'GRADING_RETURN_MANUAL');self.assertFalse(row['is_demo'])
        self.assertTrue(row['physical_receipt_confirmed']);self.assertFalse(row['owner_confirmed_demo']);self.assertFalse(row['real_shipment_created'])
        self.assertEqual(Submission.objects.get(pk=self.id).status,'RESULT_CONFIRMED')

    def test_demo_and_actual_request_lists_do_not_mix(self):
        self.ready();row,_=self.create()
        self.assertEqual(flow.listing(self.req(self.owner))['items'],[])
        self.assertEqual(flow.listing(self.req(self.owner),mode='MANUAL')['items'][0]['id'],row['id'])
        self.error(ErrorCode.NOT_FOUND,flow.detail,self.req(self.owner),row['id'])
        self.error(ErrorCode.WORKFLOW_MODE,fixture.GradingReturnTests.owner_action,self,row,'CANCELLED')

    def test_demo_result_cannot_be_used_as_actual_return(self):
        result,_=fixture.GradingReturnTests.record(self);fixture.GradingReturnTests.decide(self,result,requested_action='RETURN_DOMESTIC')
        self.error(ErrorCode.GRADING_RETURN_INELIGIBLE,self.create)

    def test_actual_result_cannot_be_used_as_demo_return(self):
        self.ready();self.error(ErrorCode.GRADING_RETURN_INELIGIBLE,fixture.GradingReturnTests.create,self)

    def test_explicit_address_owner_and_operations_confirmation(self):
        self.ready()
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.create,demo_accepted=False)
        self.error(ErrorCode.GRADING_RETURN_ACK_REQUIRED,self.create,confirm_address=False)
        self.error(ErrorCode.NOT_FOUND,self.create,address_id=self.other_address.pk)
        self.assertEqual(Request.objects.count(),0)

    def test_actual_admin_permission_is_distinct(self):
        self.ready();row,_=self.create()
        self.operator.user_permissions.remove(Permission.objects.get(content_type__app_label='grading',codename='manage_manual_grading_returns'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.progress,row,'PACKED')

    def test_admin_event_evidence_is_required_and_owner_private(self):
        self.ready();row,_=self.create()
        self.error(ErrorCode.VALIDATION_INVALID,self.progress,row,'PACKED',evidence_reference=None)
        row,_=self.progress(row,'PACKED');self.assertIsNotNone(row['events'][-1]['evidence_reference'])
        owner=flow.detail(self.req(self.owner),row['id'],mode='MANUAL')
        self.assertTrue(all(e['actor_id'] is None and e['evidence_reference'] is None for e in owner['events']))

    def test_nonce_revision_and_evidence_binding(self):
        self.ready();nonce=uuid.uuid4();row,_=self.create(client_reference=nonce)
        same,changed=self.create(client_reference=nonce);self.assertFalse(changed);self.assertEqual(same['id'],row['id'])
        nonce=uuid.uuid4();evidence=uuid.uuid4();observed=timezone.now()
        packed,_=self.progress(row,'PACKED',client_reference=nonce,evidence_reference=evidence,observed_at=observed)
        same,changed=self.progress(row,'PACKED',client_reference=nonce,evidence_reference=evidence,observed_at=observed);self.assertFalse(changed)
        self.error(ErrorCode.CONFLICT,self.progress,row,'PACKED',client_reference=nonce,evidence_reference=uuid.uuid4(),observed_at=observed)

    def test_audit_failure_rolls_back_actual_progress(self):
        self.ready();row,_=self.create()
        with patch.object(Event.objects,'create',side_effect=RuntimeError('audit failure')):
            with self.assertRaises(RuntimeError):self.progress(row,'PACKED')
        self.assertEqual(Request.objects.get().status,'REQUESTED');self.assertEqual(Request.objects.get().revision,1)

    def test_owner_cancel_remains_available_when_new_operations_disabled(self):
        self.ready();row,_=self.create();settings.POLICY['manual_operations']['enabled']=False
        cancelled,_=self.owner_action(row,'CANCELLED');self.assertEqual(cancelled['status'],'CANCELLED')

    def test_terminal_private_cleanup_redacts_evidence_references(self):
        row=self.shipped();row,_=self.progress(row,'DELIVERED');row,_=self.owner_action(row,'OWNER_CONFIRMED')
        with patch('apps.grading.returns.timezone.now',return_value=row['private_expires_at']):
            self.assertEqual(flow.prune(),1)
        self.assertFalse(Event.objects.exclude(evidence_reference=None).exists());self.assertEqual(Request.objects.get().address_snapshot,{})

    def test_graphql_actual_request_progress_and_receipt(self):
        from apps.core.schema import schema
        self.ready()
        query='mutation($s:ID!,$a:ID!,$n:UUID!,$v:Int!){requestMyGradingReturn(submissionId:$s,addressId:$a,clientReference:$n,expectedSubmissionRevision:$v,operationsConfirmed:true,confirmAddress:true){ok request{id isDemo revision} errors{code}}}'
        result=schema.execute(query,variable_values=dict(s=str(self.id),a=str(self.address.pk),n=str(uuid.uuid4()),v=Submission.objects.get(pk=self.id).revision),context_value=self.req(self.owner))
        self.assertIsNone(result.errors);self.assertTrue(result.data['requestMyGradingReturn']['ok']);self.assertFalse(result.data['requestMyGradingReturn']['request']['isDemo'])
        row=result.data['requestMyGradingReturn']['request']
        query='mutation($id:ID!,$n:UUID!,$e:UUID!,$t:DateTime!){adminProgressGradingReturn(id:$id,clientReference:$n,expectedRevision:1,status:"PACKED",observedAt:$t,operationsConfirmed:true,evidenceReference:$e,message:"Contents packed and checked."){ok request{isDemo status events{evidenceReference}} errors{code}}}'
        result=schema.execute(query,variable_values=dict(id=row['id'],n=str(uuid.uuid4()),e=str(uuid.uuid4()),t=timezone.now().isoformat()),context_value=self.req())
        self.assertIsNone(result.errors);self.assertTrue(result.data['adminProgressGradingReturn']['ok'])
