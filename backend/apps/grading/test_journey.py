# SPDX-License-Identifier: AGPL-3.0-only
"""Full GradeSubmit branches, per-card observations, delegation and immutable correction audit."""
import copy
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.db import transaction
from django.test import TestCase, Client
from django.utils import timezone
from graphql import parse, validate

from apps.accounts.models import User, Address
from apps.catalog.models import ManagedProduct
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema
from apps.fuzcake.models import Persona
from apps.stores.models import Store
from apps.warehouse import services as warehouse
from apps.warehouse.models import Holding
from . import (journey as j, journey_owner as owner_ops, journey_publication as publication,
    batches, receipts, results, returns, return_batches, listings, cases, test_batches as fixture)
from .models import (Submission, SubmissionEvent, GradeSubmitJourney as Journey, GradeSubmitEvent as Event,
    GradeSubmitCommand as Command, GradingBatch, BatchMember, GradingResult, GradingResultDecision,
    GradingReturnBatch, GradingReturnRequest, GradingListingRequest, GradingCase)


class JourneyFixture:
    @classmethod
    def setUpTestData(cls):
        fixture.BatchTests.setUpTestData.__func__(cls)
        cls.operator.user_permissions.add(*Permission.objects.filter(content_type__app_label__in=['grading','warehouse'],
            codename__in=['view_grading_journeys','manage_grading_journeys','operate_fuzcake_grading',
                         'record_grading_results','record_manual_grading_results','manage_grading_return_batches',
                         'manage_manual_grading_returns','view_storage','manage_storage','review_grading_cases',
                         'view_grading_listing_requests','review_grading_listing_requests']))
        cls.operator.user_permissions.add(Permission.objects.get(content_type__app_label='catalog',codename='manage_all_products'))

    raw=fixture.BatchTests.raw
    req=fixture.BatchTests.req
    confirm=fixture.BatchTests.confirm
    proof=fixture.BatchTests.proof
    dispatch_values=fixture.BatchTests.dispatch_values
    dispatch=fixture.BatchTests.dispatch
    error=fixture.BatchTests.error

    def setUp(self):
        p=copy.deepcopy(settings.POLICY)
        p['grading_submissions'].update(enabled=True,intake_instructions='Actual receiving location.',responsibility_notice='Recorded custody terms.')
        for key in ('grading_journey','grading_receipts','grading_batches','grading_results','grading_returns',
                    'grading_return_batches','grading_cases','grading_listings','manual_operations','warehouse'):
            p[key]['enabled']=True
        p['grading_journey']['fuzcake_delegation_enabled']=True
        p['grading_results']['manual_enabled']=True;p['grading_batches']['minimum_cards']=1
        self.enterContext(self.settings(POLICY=p))
        self.first=self.confirm(self.owner);self.second=self.confirm(self.other)
        self.ids=[self.first['id'],self.second['id']]

    def milestone(self, stage, scope='SUBMISSION', id=None, refs=None, **changes):
        id=id or self.first['id']
        preview=j.preview(self.req(),scope,id,stage,refs,kind=changes.get('kind','MILESTONE'))
        values=dict(scope_kind=scope,scope_id=id,milestone=stage,preview_digest=preview['preview_digest'],
            client_reference=uuid.uuid4(),occurred_at=timezone.now(),operations_confirmed=True,
            evidence_reference=uuid.uuid4(),public_message='Actual source records and affected cards checked.',card_references=refs)
        values.update(changes)
        return j.record(self.req(),**values)

    def initial(self, prepare=True):
        for id in self.ids:
            self.milestone('REQUEST_RECEIVED',id=id)
            self.milestone('CARDS_RECEIVED',id=id)
            self.milestone('CHECKING_CARD_INFORMATION',scope='CARD',id=id,refs=['declared-1'])
            self.milestone('WAITING_FOR_BATCH',id=id)
        self.batch=batches.create(self.req(),'journey-test-batch',self.ids)[0]
        for id in self.ids:self.milestone('ADDED_TO_BATCH',id=id)
        if prepare:self.milestone('PREPARING_DEPARTURE','OUTBOUND_BATCH',self.batch['id'])

    def at_grader(self):
        self.initial();self.batch=self.dispatch(self.batch)
        for stage in ('ARRIVED_DESTINATION_COUNTRY','MOVING_DESTINATION_WAREHOUSE','DESTINATION_WAREHOUSE_RECEIVING'):
            self.milestone(stage,'OUTBOUND_BATCH',self.batch['id'])
        for id in self.ids:self.milestone('VERIFYING_CARD_INFORMATION','CARD',id,['declared-1'])
        for stage in ('PREPARING_DELIVERY_TO_GRADER','HANDING_OVER_TO_GRADER'):
            self.milestone(stage,'OUTBOUND_BATCH',self.batch['id'])
        self.batch=batches.progress(self.req(),self.batch['id'],uuid.uuid4(),self.batch['revision'],'DELIVERED',timezone.now(),'The grader received the whole batch.')[0]
        self.milestone('GRADING_IN_PROGRESS','OUTBOUND_BATCH',self.batch['id'])
        self.milestone('RECEIVING_GRADED_CARDS','OUTBOUND_BATCH',self.batch['id'])

    def manual_result(self,id,action='RETURN_DOMESTIC'):
        value=dict(received_at=timezone.now(),carrier='Foreign receiving warehouse',tracking_number='FOREIGN-REFERENCE',
            public_message='Manually checked grading results, not independently certified.',
            cards=[dict(reference=card['reference'],outcome='GRADED',identity_matches=True,grade='9',certificate_number='TEST-CERT-'+str(id)+'-'+card['reference'],reason='',notes='') for card in BatchMember.objects.get(submission_id=id,active=True).cards])
        report=results.record_manual(self.req(),id,uuid.uuid4(),Submission.objects.get(pk=id).revision,value,True,uuid.uuid4())[0]
        owner=Submission.objects.get(pk=id).owner
        results.decide_manual(self.req(owner),id,report['id'],uuid.uuid4(),Submission.objects.get(pk=id).revision,'CONFIRM',True,action)
        return report

    def ready_results(self,actions=None):
        self.at_grader()
        for id,action in zip(self.ids,actions or ['RETURN_DOMESTIC']*len(self.ids)):
            self.manual_result(id,action);self.milestone('RESULTS_READY',id=id)

    def inbound(self):
        return return_batches.dispatch(self.req(),self.batch['id'],uuid.uuid4(),'Manual return carrier','RETURN-BATCH-1',
            timezone.now(),True,uuid.uuid4(),'Return parcel physically handed to the carrier.')[0]

    def owner_action(self,id,operation,arguments,**changes):
        values=dict(submission_id=id,operation=operation,arguments=arguments,client_reference=uuid.uuid4(),operations_confirmed=True)
        values.update(changes);return owner_ops.execute(self.req(),**values)


    def listing_ready(self):
        self.ready_results(['LIST_FOR_SALE','HOLD']);id=self.ids[0]
        User.objects.filter(pk=self.owner.pk).update(role='SELLER')
        Store.objects.create(owner=self.owner,name='Returned Cards',slug='journey-returned-cards')
        native=dict(id='listing-channel',currencyCode='USD',isActive=True)
        self.enterContext(patch('apps.catalog.management.admin_query',return_value={'channel':native}))
        offer=listings.offer(self.req(self.owner),id)
        request=listings.create(self.req(self.owner),id,'actual-1',uuid.uuid4(),offer['submission_revision'],offer['offer_digest'],
            '', '125.50','USD','NEAR_MINT','ENGLISH',True)[0]
        self.milestone('LISTING_HANDOFF','CARD',id,['declared-1'])
        return request



class GradeSubmitTests(JourneyFixture,TestCase):
    def test_full_22_stage_return_branch_uses_real_sources_and_owner_confirmation(self):
        self.ready_results();parcel=self.inbound()
        for stage in j.RETURN_PATH[:3]:self.milestone(stage,'INTERNATIONAL_RETURN',parcel['id'])
        parcel=return_batches.progress(self.req(),parcel['id'],uuid.uuid4(),parcel['revision'],'RECEIVED',timezone.now(),True,uuid.uuid4(),'Local warehouse received the return parcel.')[0]
        self.milestone('RECEIVED_LOCAL_WAREHOUSE','INTERNATIONAL_RETURN',parcel['id'])
        for id in self.ids:
            owner=Submission.objects.get(pk=id).owner
            address=Address.objects.create(user=owner,recipient='Actual recipient',phone_number='+84901234567',street_line1='12 Example Street',city='Example City',country='VN')
            request=returns.create(self.req(owner),id,address.pk,uuid.uuid4(),Submission.objects.get(pk=id).revision,True,True,mode='MANUAL')[0]
            for status in ('PACKED','IN_TRANSIT','DELIVERED'):
                request=returns.update(self.req(),request['id'],uuid.uuid4(),request['revision'],status,True,
                    observed_at=timezone.now(),message='Operator checked the parcel progress.',
                    carrier='Local carrier' if status=='IN_TRANSIT' else '',tracking_number='LOCAL-1' if status=='IN_TRANSIT' else '',
                    staff=True,mode='MANUAL',evidence_reference=uuid.uuid4())[0]
                if status=='IN_TRANSIT':self.milestone('ON_THE_WAY_TO_OWNER','OWNER_RETURN',request['id'])
            self.milestone('DELIVERED_TO_OWNER','OWNER_RETURN',request['id'])
            self.error(ErrorCode.GRADING_JOURNEY_SOURCE,self.milestone,'JOURNEY_COMPLETED',id=id)
            returns.update(self.req(owner),request['id'],uuid.uuid4(),request['revision'],'OWNER_CONFIRMED',True,mode='MANUAL')
            if id==self.ids[0]:
                GradingReturnRequest.objects.filter(pk=request['id']).update(private_expires_at=timezone.now()-timedelta(seconds=1))
                returns.prune()
                self.assertIsNotNone(GradingReturnRequest.objects.get(pk=request['id']).redacted_at)
            self.milestone('JOURNEY_COMPLETED',id=id)
            state=j.detail(self.req(owner),id)
            self.assertEqual(state['status'],'COMPLETED');self.assertFalse(state['provider_verified'])
            self.assertEqual(state['cards'][0]['milestone'],'JOURNEY_COMPLETED')
            self.assertEqual(Submission.objects.get(pk=id).status,'RESULT_CONFIRMED')
        stages=set(Event.objects.filter(journey__submission_id=self.ids[0],kind='MILESTONE').values_list('milestone',flat=True))
        self.assertEqual(stages,set(j.LINEAR+j.RETURN_PATH+['JOURNEY_COMPLETED']))
        self.assertFalse(GradingResult.objects.get(submission_id=self.ids[0]).payload['cards'][0]['certificate_verified'])

    def test_batch_preview_is_complete_and_fanout_rolls_back_on_a_later_failure(self):
        self.initial()
        self.batch=self.dispatch(self.batch)
        preview=j.preview(self.req(),'OUTBOUND_BATCH',self.batch['id'],'ARRIVED_DESTINATION_COUNTRY')
        self.assertEqual([row['submission_id'] for row in preview['affected']],self.ids)
        count=Command.objects.count();before=list(Journey.objects.values_list('revision',flat=True))
        original=Event.objects.create;calls=[]
        def fail(**values):
            calls.append(1)
            if len(calls)==2:raise RuntimeError('Second fanout audit failed')
            return original(**values)
        with patch.object(Event.objects,'create',side_effect=fail),self.assertRaises(RuntimeError):
            self.milestone('ARRIVED_DESTINATION_COUNTRY','OUTBOUND_BATCH',self.batch['id'])
        self.assertEqual(Command.objects.count(),count)
        self.assertEqual(list(Journey.objects.values_list('revision',flat=True)),before)

    def test_a_stale_source_preview_conflicts_without_writing_any_journey(self):
        self.initial();preview=j.preview(self.req(),'OUTBOUND_BATCH',self.batch['id'],'PREPARING_DEPARTURE')
        self.batch=self.dispatch(self.batch);before=Event.objects.count()
        self.error(ErrorCode.CONFLICT,self.milestone,'PREPARING_DEPARTURE','OUTBOUND_BATCH',self.batch['id'],preview_digest=preview['preview_digest'])
        self.assertEqual(Event.objects.count(),before)

    def test_replay_returns_receipt_without_resurrecting_an_earlier_milestone(self):
        preview=j.preview(self.req(),'SUBMISSION',self.ids[0],'REQUEST_RECEIVED')
        values=dict(scope_kind='SUBMISSION',scope_id=self.ids[0],milestone='REQUEST_RECEIVED',preview_digest=preview['preview_digest'],client_reference=uuid.uuid4(),
            occurred_at=timezone.now(),operations_confirmed=True,evidence_reference=uuid.uuid4(),public_message='Request actually received.')
        result=j.record(self.req(),**values);self.milestone('CARDS_RECEIVED')
        self.assertFalse(j.record(self.req(),**values)['recorded'])
        self.assertEqual(j.command_result(self.req(),values['client_reference'])['command_id'],result['command_id'])
        self.assertEqual(Journey.objects.get(submission_id=self.ids[0]).cards['declared-1'],'CARDS_RECEIVED')
        self.error(ErrorCode.CONFLICT,j.record,self.req(),**{**values,'public_message':'Different payload'})

    def test_checks_are_per_card_keep_history_and_require_reason_and_new_evidence(self):
        self.milestone('REQUEST_RECEIVED');self.milestone('CARDS_RECEIVED')
        self.error(ErrorCode.VALIDATION_INVALID,self.milestone,'CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_REQUIRED')
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_REQUIRED',reason='The card information needs another physical inspection.')
        state=j.detail(self.req(self.owner),self.ids[0])['cards'][0]
        self.assertTrue(state['check_required']);self.assertEqual(state['milestone'],'CARDS_RECEIVED')
        self.error(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED,self.milestone,'CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'])
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_RESOLVED',reason='Physical card and declared details checked again.')
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'])
        self.assertEqual(list(Event.objects.order_by('pk').values_list('kind',flat=True)),['MILESTONE','MILESTONE','CHECK_REQUIRED','CHECK_RESOLVED','MILESTONE'])

    def test_batch_arrival_cannot_verify_cards_or_skip_individual_checks(self):
        self.initial();self.batch=self.dispatch(self.batch)
        self.error(ErrorCode.VALIDATION_INVALID,j.preview,self.req(),'OUTBOUND_BATCH',self.batch['id'],'VERIFYING_CARD_INFORMATION')
        self.error(ErrorCode.GRADING_JOURNEY_STATE,self.milestone,'PREPARING_DELIVERY_TO_GRADER','OUTBOUND_BATCH',self.batch['id'])

    def test_legacy_adoption_records_one_current_observation_without_fake_past_dates(self):
        self.batch=batches.create(self.req(),'legacy-tracked-later',self.ids)[0];self.batch=self.dispatch(self.batch)
        self.batch=batches.progress(self.req(),self.batch['id'],uuid.uuid4(),self.batch['revision'],'DELIVERED',timezone.now(),'Actual delivery reported.')[0]
        self.milestone('GRADING_IN_PROGRESS','OUTBOUND_BATCH',self.batch['id'],kind='ADOPTED',reason='Begin tracking the existing confirmed grader delivery.')
        self.assertEqual(Event.objects.count(),2)
        self.assertEqual(set(Event.objects.values_list('kind',flat=True)),{'ADOPTED'})
        self.assertFalse(Event.objects.filter(milestone='REQUEST_RECEIVED').exists())
        self.error(ErrorCode.GRADING_JOURNEY_STATE,self.milestone,'GRADING_IN_PROGRESS','OUTBOUND_BATCH',self.batch['id'],kind='ADOPTED',reason='Cannot adopt an already tracked card.')

    def test_forward_adoption_keeps_prior_observations_without_fabricating_missing_stages(self):
        self.initial();self.batch=self.dispatch(self.batch)
        self.batch=batches.progress(self.req(),self.batch['id'],uuid.uuid4(),self.batch['revision'],'DELIVERED',timezone.now(),'Actual delivery reported.')[0]
        self.milestone('GRADING_IN_PROGRESS','OUTBOUND_BATCH',self.batch['id'],kind='ADOPTED',reason='Resume tracking from the independently recorded delivery.')
        self.assertEqual(Journey.objects.get(submission_id=self.ids[0]).cards['declared-1'],'GRADING_IN_PROGRESS')
        self.assertTrue(Event.objects.filter(milestone='REQUEST_RECEIVED').exists())
        self.assertFalse(Event.objects.filter(milestone='ARRIVED_DESTINATION_COUNTRY').exists())

    def test_late_preparation_observation_cannot_be_dated_after_actual_dispatch(self):
        self.initial(False);actual_preparation=timezone.now();self.batch=self.dispatch(self.batch)
        self.error(ErrorCode.VALIDATION_INVALID,self.milestone,'PREPARING_DEPARTURE','OUTBOUND_BATCH',self.batch['id'])
        self.milestone('PREPARING_DEPARTURE','OUTBOUND_BATCH',self.batch['id'],occurred_at=actual_preparation)

    def test_chronology_ack_foreign_card_and_unsupported_scope_fail_before_writes(self):
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.milestone,'REQUEST_RECEIVED',operations_confirmed=False)
        self.error(ErrorCode.VALIDATION_INVALID,self.milestone,'REQUEST_RECEIVED',occurred_at=timezone.now()+timedelta(days=1))
        self.error(ErrorCode.VALIDATION_INVALID,self.milestone,'REQUEST_RECEIVED',occurred_at=timezone.now()-timedelta(days=400))
        self.error(ErrorCode.NOT_FOUND,j.preview,self.req(),'CARD',self.ids[0],'CHECKING_CARD_INFORMATION',['foreign'])
        self.error(ErrorCode.VALIDATION_INVALID,j.preview,self.req(),'WALLET',self.ids[0],'REQUEST_RECEIVED')
        self.assertFalse(Journey.objects.exists())

    def test_owner_admin_privacy_current_session_and_no_read_side_effects(self):
        self.milestone('REQUEST_RECEIVED',internal_note='PRIVATE-STAFF-NOTE')
        before=(Event.objects.count(),Command.objects.count())
        for _ in range(2):j.detail(self.req(self.owner),self.ids[0]);j.history(self.req(self.owner),self.ids[0])
        history=j.history(self.req(self.owner),self.ids[0])
        self.assertNotIn('PRIVATE-STAFF-NOTE',str(history));self.assertNotIn('evidence_reference',str(history));self.assertNotIn('actor_id',str(history))
        self.assertEqual((Event.objects.count(),Command.objects.count()),before)
        self.error(ErrorCode.NOT_FOUND,j.detail,self.req(self.other),self.ids[0])
        self.error(ErrorCode.NOT_FOUND,j.detail,self.req(),self.ids[0])
        self.assertIn('PRIVATE-STAFF-NOTE',str(j.history(self.req(),self.ids[0],staff=True)))
        User.objects.filter(pk=self.operator.pk).update(session_version=1)
        self.error(ErrorCode.AUTH_REQUIRED,j.preview,self.req(),'SUBMISSION',self.ids[0],'CARDS_RECEIVED')

    def test_queue_filters_counts_and_cursors_are_owner_and_filter_bound(self):
        self.milestone('REQUEST_RECEIVED')
        data=j.listing(self.req(),staff=True,first=1)
        self.assertEqual(data['total_count'],2);self.assertTrue(data['has_next_page'])
        self.assertEqual(j.listing(self.req(),staff=True,first=1,cursor=data['next_cursor'])['total_count'],2)
        self.error(ErrorCode.VALIDATION_INVALID,j.listing,self.req(self.owner),cursor=data['next_cursor'])
        self.error(ErrorCode.VALIDATION_INVALID,j.listing,self.req(),staff=True,status='ACTIVE',cursor=data['next_cursor'])
        self.assertEqual(j.listing(self.req(self.owner),status='ACTIVE')['total_count'],1)
        self.assertEqual(j.listing(self.req(self.other),package_code=self.package.code,card_query=self.other.username)['total_count'],1)

    def test_graphql_exposes_typed_history_and_rejects_private_fields_for_owner(self):
        self.milestone('REQUEST_RECEIVED')
        client=Client();client.force_login(self.owner)
        result=client.post('/graphql/',json.dumps({'query':'query($id:ID!){myGradeSubmitJourney(submissionId:$id){status cards{reference milestone}} myGradeSubmitHistory(submissionId:$id){items{kind capacity}}}',
            'variables':{'id':str(self.ids[0])}}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertEqual(result['data']['myGradeSubmitJourney']['status'],'ACTIVE')
        result=client.post('/graphql/',json.dumps({'query':'query($id:ID!){myGradeSubmitHistory(submissionId:$id){items{internalNote actorId}}}',
            'variables':{'id':str(self.ids[0])}}),content_type='application/json').json()
        self.assertIn('errors',result)
        browser=Client(enforce_csrf_checks=True);browser.force_login(self.operator)
        self.assertEqual(browser.post('/graphql/',json.dumps({'query':'mutation{recordAdminGradeSubmitMilestone(scopeKind:"SUBMISSION",scopeId:"1",milestone:"REQUEST_RECEIVED",previewDigest:"x",clientReference:"'+str(uuid.uuid4())+'",occurredAt:"'+timezone.now().isoformat()+'",operationsConfirmed:true,evidenceReference:"'+str(uuid.uuid4())+'",publicMessage:"Check"){ok}}'}),content_type='application/json').status_code,403)

    def test_preview_explains_blockers_and_binds_the_exact_correction_kind(self):
        self.milestone('REQUEST_RECEIVED');self.milestone('CARDS_RECEIVED')
        preview=j.preview(self.req(),'CARD',self.ids[0],'CHECKING_CARD_INFORMATION',['declared-1'])
        self.assertTrue(preview['can_record'])
        self.error(ErrorCode.CONFLICT,self.milestone,'CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],
            kind='CHECK_REQUIRED',reason='Actual inspection required.',preview_digest=preview['preview_digest'])
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_REQUIRED',reason='Actual inspection required.')
        blocked=j.preview(self.req(),'CARD',self.ids[0],'CHECKING_CARD_INFORMATION',['declared-1'])
        self.assertFalse(blocked['can_record'])
        self.assertEqual(blocked['affected'][0]['blockers'][0]['code'],'GRADING_JOURNEY_REVIEW_REQUIRED')

    def test_catalog_contains_numbered_22_stages_and_explicit_alternatives(self):
        numbers={number.rstrip('AB') for _,number,_,_ in j.CATALOG if number.rstrip('AB').isdigit()}
        self.assertEqual(numbers,{str(value) for value in range(1,23)})
        self.assertNotIn('RETURNING_TO_COUNTRY',j.NEXT['LISTING_HANDOFF'])
        self.assertNotIn('JOURNEY_COMPLETED',j.NEXT['RESULTS_READY'])


class GradeSubmitBranchTests(JourneyFixture,TestCase):
    def test_storage_and_extension_branch_completes_only_after_real_owner_release(self):
        self.ready_results(['HOLD','HOLD'])
        id=self.ids[0]
        offer=warehouse.offer(self.req(self.owner),id)
        holding=warehouse.create(self.req(self.owner),id,uuid.uuid4(),offer['submission_revision'],offer['terms_digest'],True)[0]
        self.milestone('STORAGE',id=id)
        self.error(ErrorCode.GRADING_JOURNEY_SOURCE,self.milestone,'JOURNEY_COMPLETED',id=id)
        holding=warehouse.change(self.req(),holding['id'],uuid.uuid4(),holding['revision'],'RECEIVE',True,staff=True,
            observed_at=timezone.now(),message='Actual cards received in the vault.',internal_location='Private vault',evidence_reference=uuid.uuid4())[0]
        pending=warehouse.extend(self.req(self.owner),holding['id'],uuid.uuid4(),holding['revision'],1,warehouse.money(settings.POLICY['warehouse']['daily_fee_usd'],'USD'),True)[0]
        from apps.warehouse.models import Extension
        extension=Extension.objects.get(holding_id=holding['id'])
        holding=warehouse.review_extension(self.req(),holding['id'],extension.pk,uuid.uuid4(),pending['revision'],1,'APPROVED',True,
            staff=True,message='The separately accepted extension was approved.',evidence_reference=uuid.uuid4())[0]
        holding=warehouse.change(self.req(self.owner),holding['id'],uuid.uuid4(),holding['revision'],'REQUEST_WITHDRAWAL',True)[0]
        for action in ('READY_FOR_RELEASE','HAND_OVER'):
            holding=warehouse.change(self.req(),holding['id'],uuid.uuid4(),holding['revision'],action,True,staff=True,
                observed_at=timezone.now(),message='Custody handover physically checked.',evidence_reference=uuid.uuid4())[0]
        self.error(ErrorCode.GRADING_JOURNEY_SOURCE,self.milestone,'JOURNEY_COMPLETED',id=id)
        warehouse.change(self.req(self.owner),holding['id'],uuid.uuid4(),holding['revision'],'CONFIRM_RELEASE',True)
        self.milestone('JOURNEY_COMPLETED',id=id)
        self.assertEqual(j.detail(self.req(self.owner),id)['status'],'COMPLETED')
        self.assertFalse(Event.objects.filter(journey__submission_id=id,milestone__in=j.RETURN_PATH).exists())

    def test_listing_intent_draft_and_publication_observation_are_distinct(self):
        request=self.listing_ready();id=self.ids[0]
        self.assertEqual(j.detail(self.req(self.owner),id)['cards'][0]['listing_state'],'REQUESTED')
        self.error(ErrorCode.GRADING_JOURNEY_SOURCE,self.milestone,'JOURNEY_COMPLETED',id=id)
        request=listings.decide(self.req(),request['id'],uuid.uuid4(),request['revision'],'APPROVED',True,staff=True,
            message='The checked card was handed to the catalog as a draft.',evidence_reference=uuid.uuid4(),product_type_id='card-type')[0]
        self.assertEqual(j.detail(self.req(self.owner),id)['cards'][0]['listing_state'],'DRAFT_CREATED')
        product=ManagedProduct.objects.get();self.assertFalse(product.desired_published)
        self.milestone('JOURNEY_COMPLETED',id=id)
        self.assertEqual(j.detail(self.req(self.owner),id)['status'],'COMPLETED')
        ManagedProduct.objects.filter(pk=product.pk).update(saleor_id='native-public-card',sync_status='READY',desired_published=True)
        nonce=uuid.uuid4()
        with patch('apps.grading.journey_publication.saleor_query',return_value={'product':{'id':'native-public-card'}}) as native:
            result=publication.observe(self.req(),request['id'],nonce,product.revision,True)
            self.assertFalse(publication.observe(self.req(),request['id'],nonce,product.revision,True)['recorded'])
            self.assertEqual(native.call_count,1)
        self.assertTrue(result['recorded'])
        self.assertEqual(j.detail(self.req(self.owner),id)['cards'][0]['listing_state'],'PUBLICATION_OBSERVED')
        ManagedProduct.objects.filter(pk=product.pk).update(revision=product.revision+1)
        self.assertEqual(j.detail(self.req(self.owner),id)['cards'][0]['listing_state'],'DRAFT_CREATED')
        from apps.commerce.tests.test_orders import schema as pinned_schema
        self.assertEqual(validate(pinned_schema(),parse(publication.PUBLICATION)),[])

    def test_completed_journey_reopens_for_inspection_and_requires_a_fresh_completion(self):
        request=self.listing_ready();id=self.ids[0]
        listings.decide(self.req(),request['id'],uuid.uuid4(),request['revision'],'APPROVED',True,staff=True,
            message='Actual request checked.',evidence_reference=uuid.uuid4(),product_type_id='card-type')
        self.milestone('JOURNEY_COMPLETED',id=id)
        old=Event.objects.filter(journey__submission_id=id,milestone='JOURNEY_COMPLETED').get()
        self.milestone('VERIFYING_CARD_INFORMATION','CARD',id,['declared-1'],kind='CHECK_REQUIRED',reason='Inspect a reported discrepancy without rewriting the grade.')
        self.assertEqual(j.detail(self.req(self.owner),id)['status'],'ACTIVE')
        self.assertEqual(j.detail(self.req(self.owner),id)['cards'][0]['current_milestone'],'VERIFYING_CARD_INFORMATION')
        self.milestone('VERIFYING_CARD_INFORMATION','CARD',id,['declared-1'],kind='CHECK_RESOLVED',reason='The recorded card details were physically confirmed again.')
        self.assertEqual(j.detail(self.req(self.owner),id)['status'],'ACTIVE')
        self.milestone('JOURNEY_COMPLETED',id=id)
        self.assertEqual(Event.objects.filter(journey__submission_id=id,milestone='JOURNEY_COMPLETED').count(),2)
        self.assertTrue(Event.objects.filter(pk=old.pk).exists())

    def test_open_support_case_blocks_completion_and_is_not_closed_by_timeline(self):
        request=self.listing_ready();id=self.ids[0]
        listings.decide(self.req(),request['id'],uuid.uuid4(),request['revision'],'APPROVED',True,staff=True,
            message='Actual request checked.',evidence_reference=uuid.uuid4(),product_type_id='card-type')
        case=cases.open_case(self.req(self.owner),id,uuid.uuid4(),'DELAYED','Please investigate the actual grading delay.')[0]
        self.error(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED,self.milestone,'JOURNEY_COMPLETED',id=id)
        self.assertEqual(GradingCase.objects.get(pk=case['id']).status,'OPEN')
        cases.review(self.req(),case['id'],case['revision'],'IN_REVIEW','ACKNOWLEDGED','The case is being investigated.')
        self.error(ErrorCode.GRADING_JOURNEY_REVIEW_REQUIRED,self.milestone,'JOURNEY_COMPLETED',id=id)
        self.assertEqual(GradingCase.objects.get(pk=case['id']).status,'IN_REVIEW')
        self.assertFalse(Event.objects.filter(journey__submission_id=id,milestone='JOURNEY_COMPLETED').exists())

    def test_mixed_result_choices_keep_the_whole_parcel_but_only_return_branch_timeline(self):
        self.ready_results(['RETURN_DOMESTIC','HOLD']);parcel=self.inbound()
        preview=j.preview(self.req(),'INTERNATIONAL_RETURN',parcel['id'],'RETURNING_TO_COUNTRY')
        self.assertEqual([value['submission_id'] for value in preview['affected']],[self.ids[0]])
        self.milestone('RETURNING_TO_COUNTRY','INTERNATIONAL_RETURN',parcel['id'])
        self.assertEqual(len(GradingReturnBatch.objects.get(pk=parcel['id']).manifest),2)
        self.assertEqual(Journey.objects.get(submission_id=self.ids[1]).cards['declared-1'],'RESULTS_READY')


class FuzcakeGradeSubmitTests(JourneyFixture,TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(self.settings(FUZCAKE_ENABLED=True))
        for index,user in enumerate((self.owner,self.other,self.operator),1):Persona.objects.create(user=user,index=index)

    def test_admin_intake_creation_keeps_actual_actor_and_explicit_delegated_consent(self):
        from . import access
        values=dict(owner_id=str(self.owner.pk),client_reference=uuid.uuid4(),operations_confirmed=True,
            package_code=self.package.code,expected_package_revision=1,terms_version='intake-v1',accepted_terms=True,
            cards=[dict(reference='delegated-intake',name='Physical card',set_name='',number='',language='English',notes='',declared_value='80')])
        result=owner_ops.submit(self.req(),**values)
        row=Submission.objects.get(pk=result['affected'][0])
        self.assertEqual(row.owner_id,self.owner.pk)
        self.assertEqual(row.policy_snapshot['acceptance_capacity'],'DELEGATED_OWNER')
        self.assertEqual(row.events.get().actor_id,self.operator.pk)
        self.assertEqual(row.journey.phase,'NOT_STARTED')
        self.assertFalse(owner_ops.submit(self.req(),**values)['recorded'])
        self.error(ErrorCode.CONFLICT,owner_ops.submit,self.req(),**{**values,'owner_id':str(self.other.pk)})
        self.assertEqual(access.owner(self.operator).pk,self.operator.pk)
        self.assertFalse(Submission.objects.filter(owner=self.operator,client_reference=values['client_reference']).exists())
        response=schema.execute('''mutation($owner:ID!,$nonce:UUID!,$cards:[SubmissionCardInput!]!,$package:String!){
          submitAdminFuzcakeGrading(ownerId:$owner,clientReference:$nonce,operationsConfirmed:true,
            packageCode:$package,expectedPackageRevision:1,cards:$cards,termsVersion:"intake-v1",acceptedTerms:true){ok recorded affected errors{code}}
        }''',context_value=self.req(),variable_values=dict(owner=str(self.other.pk),nonce=str(uuid.uuid4()),package=self.package.code,
            cards=[dict(reference='typed-intake',name='Physical card',setName='',number='',language='English',notes='',declaredValue='80')]))
        self.assertIsNone(response.errors,response.errors)
        self.assertTrue(response.data['submitAdminFuzcakeGrading']['ok'],response.data)

    def test_admin_creation_retains_consent_and_persona_guards(self):
        values=dict(owner_id=str(self.owner.pk),client_reference=uuid.uuid4(),operations_confirmed=True,
            package_code=self.package.code,expected_package_revision=1,terms_version='intake-v1',accepted_terms=True,
            cards=[dict(reference='guarded-intake',name='Physical card',set_name='',number='',language='English',notes='',declared_value='80')])
        self.error(ErrorCode.GRADING_TERMS_REQUIRED,owner_ops.submit,self.req(),**{**values,'accepted_terms':False})
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,owner_ops.submit,self.req(),**{**values,'operations_confirmed':False})
        Persona.objects.filter(user=self.owner).delete()
        self.error(ErrorCode.AUTH_FORBIDDEN,owner_ops.submit,self.req(),**values)
        self.assertFalse(Command.objects.exists())

    def test_delegated_cancellation_and_support_actions_keep_their_source_lifecycles(self):
        values=dict(owner_id=str(self.owner.pk),client_reference=uuid.uuid4(),operations_confirmed=True,
            package_code=self.package.code,expected_package_revision=1,terms_version='intake-v1',accepted_terms=True,
            cards=[dict(reference='cancelled-intake',name='Physical card',set_name='',number='',language='English',notes='',declared_value='80')])
        id=owner_ops.submit(self.req(),**values)['affected'][0]
        self.owner_action(id,'cancelMyGradingSubmission',dict(id=str(id),expectedRevision=1))
        self.milestone('CANCELLED',id=id)
        self.assertEqual(Journey.objects.get(submission_id=id).phase,'CANCELLED')
        self.error(ErrorCode.GRADING_JOURNEY_STATE,self.milestone,'CANCELLED',id=id)
        self.owner_action(self.ids[0],'openMyGradingCase',dict(submissionId=str(self.ids[0]),kind='DELAYED',details='Investigate the actual receiving delay.'))
        case=GradingCase.objects.get()
        self.owner_action(self.ids[0],'addMyGradingCaseMessage',dict(id=str(case.pk),expectedRevision=case.revision,message='Additional owner-side operational context.'))
        case.refresh_from_db()
        self.owner_action(self.ids[0],'withdrawMyGradingCase',dict(id=str(case.pk),expectedRevision=case.revision,message='The inquiry is withdrawn.'))
        case.refresh_from_db();self.assertEqual(case.status,'WITHDRAWN')
        self.assertEqual(set(case.events.values_list('actor_id',flat=True)),{self.operator.pk})

    def test_delegated_receipt_confirmation_keeps_owner_and_actual_admin_actor(self):
        # Use a fresh intake that is awaiting its owner, not the already confirmed fixtures.
        from . import submissions
        card=dict(reference='card-delegated',name='One physical card',set_name='',number='',language='English',notes='',declared_value='80')
        row=submissions.submit(self.req(self.owner),uuid.uuid4(),self.package.code,1,[card],'intake-v1',True)[0]
        row=submissions.review(self.req(self.warehouse),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Actual intake approved.')[0]
        # Reuse the image/receipt fixture with its declared reference adjusted.
        from .test_receipts import ReceiptTests
        proxy=SimpleNamespace(row=row,received_at=timezone.now(),raw=self.raw)
        def photo(kind='PACKAGE',reference=''):
            from . import receipt_images
            return receipt_images.upload(self.req(self.warehouse),row['id'],uuid.uuid4(),row['revision'],kind,self.raw(),reference)[0]
        proxy.photo=photo
        values=ReceiptTests.values(proxy);values['cards'][0].update(declared_reference='card-delegated',name='One physical card')
        receipt=receipts.record(self.req(self.warehouse),row['id'],uuid.uuid4(),row['revision'],values)[0]
        arguments=dict(id=str(row['id']),receiptId=str(receipt['id']),expectedRevision=receipt['submission_revision'],decision='CONFIRM')
        nonce=uuid.uuid4();result=self.owner_action(row['id'],'decideMyGradingReceipt',arguments,client_reference=nonce)
        self.assertTrue(result['recorded']);self.assertFalse(self.owner_action(row['id'],'decideMyGradingReceipt',arguments,client_reference=nonce)['recorded'])
        event=SubmissionEvent.objects.filter(submission_id=row['id'],reason='OWNER_CONFIRMED').get()
        self.assertEqual(event.actor_id,self.operator.pk);self.assertEqual(event.submission.owner_id,self.owner.pk)
        command=Command.objects.get(pk=result['command_id']);self.assertEqual(command.capacity,'DELEGATED_OWNER')
        self.assertIn('DELEGATED_OWNER',str(j.history(self.req(self.owner),row['id'])))
        self.error(ErrorCode.NOT_FOUND,receipts.decide,self.req(),row['id'],receipt['id'],4,'CONFIRM')

    def test_delegation_rejects_other_submission_unknown_operations_and_false_ack(self):
        self.error(ErrorCode.NOT_FOUND,self.owner_action,self.ids[0],'cancelMyGradingSubmission',{'id':str(self.ids[1]),'expectedRevision':1})
        self.error(ErrorCode.VALIDATION_INVALID,self.owner_action,self.ids[0],'adminRecordGradingResult',{})
        self.error(ErrorCode.PARAMETER_UNKNOWN,self.owner_action,self.ids[0],'cancelMyGradingSubmission',{'id':str(self.ids[0]),'expectedRevision':1,'ownerId':str(self.other.pk)})
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.owner_action,self.ids[0],'cancelMyGradingSubmission',{},operations_confirmed=False)
        self.assertFalse(Command.objects.exists())

    def test_delegation_does_not_enable_bootstrap_nonpersona_or_role_only_access(self):
        Persona.objects.filter(user=self.owner).delete()
        self.error(ErrorCode.AUTH_FORBIDDEN,self.owner_action,self.ids[0],'cancelMyGradingSubmission',{'id':str(self.ids[0]),'expectedRevision':1})
        Persona.objects.create(user=self.owner,index=1)
        settings.POLICY['grading_journey']['fuzcake_delegation_enabled']=False
        self.error(ErrorCode.AUTH_FORBIDDEN,self.owner_action,self.ids[0],'cancelMyGradingSubmission',{'id':str(self.ids[0]),'expectedRevision':1})
        self.assertFalse(Command.objects.exists())

    def test_fuzcake_admin_can_operate_own_batch_and_manual_results_without_fake_owner(self):
        own=self.confirm(self.operator)
        batch=batches.create(self.req(),'own-fuzcake-grade-batch',[own['id']])[0]
        self.assertIn(own['id'],[item['submission_id'] for item in batch['members']])
        batch=self.dispatch(batch)
        batches.progress(self.req(),batch['id'],uuid.uuid4(),batch['revision'],'DELIVERED',timezone.now(),'Actual grader handover recorded.')
        report=self.manual_result(own['id'],'HOLD')
        self.assertEqual(GradingResult.objects.get(pk=report['id']).recorded_by_id,self.operator.pk)
        self.assertEqual(GradingResultDecision.objects.get(result_id=report['id']).owner_id,self.operator.pk)
        self.assertFalse(report['certificate_verified'])

    def test_admin_listing_uses_own_store_only_when_explicit_fuzcake_permission_is_enabled(self):
        Store.objects.create(owner=self.operator,name='Admin Grade Shop',slug='admin-grade-shop')
        self.assertEqual(listings.store_for(self.operator).owner_id,self.operator.pk)
        settings.POLICY['grading_journey']['fuzcake_delegation_enabled']=False
        self.error(ErrorCode.GRADING_LISTING_STATE,listings.store_for,self.operator)

    def test_delegated_result_and_storage_actions_retain_real_owner_and_admin_audit(self):
        self.at_grader();id=self.ids[0]
        data=dict(received_at=timezone.now(),carrier='Foreign warehouse',tracking_number='CHECKED-1',public_message='Actual report checked.',
            cards=[dict(reference='actual-1',outcome='GRADED',identity_matches=True,grade='9',certificate_number='CERT-DELEGATED',reason='',notes='')])
        report=results.record_manual(self.req(),id,uuid.uuid4(),Submission.objects.get(pk=id).revision,data,True,uuid.uuid4())[0]
        args=dict(submissionId=str(id),resultId=str(report['id']),expectedRevision=report['submission_revision'],decision='CONFIRM',resultReviewed=False,requestedAction='HOLD')
        self.error(ErrorCode.GRADING_MANUAL_RESULT_ACK_REQUIRED,self.owner_action,id,'decideMyGradingResult',args)
        self.assertFalse(GradingResultDecision.objects.filter(result_id=report['id']).exists())
        self.owner_action(id,'decideMyGradingResult',{**args,'resultReviewed':True})
        decision=GradingResultDecision.objects.get(result_id=report['id'])
        self.assertEqual(decision.owner_id,self.owner.pk)
        self.assertEqual(SubmissionEvent.objects.get(result_id=report['id'],reason='RESULTS_CONFIRMED').actor_id,self.operator.pk)
        offer=owner_ops.offer(self.req(),id,'STORAGE')
        self.owner_action(id,'requestMyStorageHolding',dict(submissionId=str(id),expectedSubmissionRevision=offer['submission_revision'],termsDigest=offer['terms_digest'],operationsConfirmed=True))
        holding=Holding.objects.get(submission_id=id)
        self.assertEqual(holding.owner_id,self.owner.pk)
        self.assertEqual(holding.events.get().actor_id,self.operator.pk)
        self.assertEqual(self.req().user.pk,self.operator.pk)
        self.error(ErrorCode.NOT_FOUND,warehouse.detail,self.req(),holding.pk)

    def test_delegated_return_needs_actual_owner_address_and_cannot_handover_before_local_receipt(self):
        self.ready_results();id=self.ids[0]
        own=Address.objects.create(user=self.owner,recipient='Owner',phone_number='+84901234567',street_line1='12 Example Street',city='Example City',country='VN')
        foreign=Address.objects.create(user=self.other,recipient='Other',phone_number='+84901234567',street_line1='99 Other Street',city='Other City',country='VN')
        args=dict(submissionId=str(id),addressId=str(foreign.pk),expectedSubmissionRevision=Submission.objects.get(pk=id).revision,operationsConfirmed=True,confirmAddress=True)
        self.error(ErrorCode.NOT_FOUND,self.owner_action,id,'requestMyGradingReturn',args)
        self.error(ErrorCode.GRADING_RETURN_ACK_REQUIRED,self.owner_action,id,'requestMyGradingReturn',{**args,'addressId':str(own.pk),'confirmAddress':False})
        self.owner_action(id,'requestMyGradingReturn',{**args,'addressId':str(own.pk)})
        parcel=GradingReturnRequest.objects.get(submission_id=id)
        self.assertEqual(parcel.owner_id,self.owner.pk);self.assertEqual(parcel.events.get().actor_id,self.operator.pk)
        returned=returns.update(self.req(),parcel.pk,uuid.uuid4(),parcel.revision,'PACKED',True,staff=True,mode='MANUAL',observed_at=timezone.now(),message='Package packed.',evidence_reference=uuid.uuid4())[0]
        self.error(ErrorCode.GRADING_RETURN_BATCH_STATE,returns.update,self.req(),parcel.pk,uuid.uuid4(),returned['revision'],'IN_TRANSIT',True,
            staff=True,mode='MANUAL',observed_at=timezone.now(),message='Do not bypass international receipt.',carrier='Local carrier',tracking_number='LOCAL-2',evidence_reference=uuid.uuid4())
        parcel.refresh_from_db();self.assertEqual(parcel.status,'PACKED')

    def test_delegated_listing_offer_and_request_keep_the_sellers_store(self):
        self.ready_results(['LIST_FOR_SALE','HOLD']);id=self.ids[0]
        User.objects.filter(pk=self.owner.pk).update(role='SELLER')
        store=Store.objects.create(owner=self.owner,name='Actual seller shop',slug='delegated-seller-shop')
        with patch('apps.catalog.management.admin_query',return_value={'channel':dict(id='channel-usd',currencyCode='USD',isActive=True)}):
            offer=owner_ops.offer(self.req(),id,'LISTING')
            self.owner_action(id,'requestMyGradingListing',dict(submissionId=str(id),cardReference='actual-1',
                expectedSubmissionRevision=offer['submission_revision'],offerDigest=offer['offer_digest'],price='100.00',
                currency='USD',condition='NEAR_MINT',language='ENGLISH',operationsConfirmed=True))
        row=GradingListingRequest.objects.get()
        self.assertEqual((row.owner_id,row.store_id),(self.owner.pk,store.pk))
        self.assertEqual(row.events.get().actor_id,self.operator.pk)
        self.assertFalse(ManagedProduct.objects.exists())

    def test_owner_action_registry_is_closed_and_schema_checked(self):
        for operation,(anchor,_) in owner_ops.OPERATIONS.items():
            field=schema.graphql_schema.mutation_type.fields.get(operation)
            self.assertIsNotNone(field,operation);self.assertIn(anchor,field.args)
        self.error(ErrorCode.VALIDATION_INVALID,self.owner_action,self.ids[0],'placeMyWalletOrder',{})


class GradeSubmitRetentionTests(JourneyFixture,TestCase):
    def test_event_limit_keeps_pending_inspection_resolution_available(self):
        self.milestone('REQUEST_RECEIVED');self.milestone('CARDS_RECEIVED')
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_REQUIRED',reason='Reinspect the physical card.')
        settings.POLICY['grading_journey']['max_events']=3
        preview=j.preview(self.req(),'CARD',self.ids[0],'CHECKING_CARD_INFORMATION',['declared-1'],kind='CHECK_RESOLVED')
        self.assertTrue(preview['can_record'])
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_RESOLVED',reason='Fresh physical inspection resolved the discrepancy.')
        self.assertFalse(Journey.objects.get(submission_id=self.ids[0]).checks)

    def test_expired_details_are_hidden_before_cleanup_and_cleanup_keeps_inspection_latch(self):
        self.milestone('REQUEST_RECEIVED');self.milestone('CARDS_RECEIVED')
        self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_REQUIRED',
            reason='PRIVATE-INSPECTION-REASON',internal_note='PRIVATE-INSPECTION-NOTE')
        event=Event.objects.order_by('-pk').first()
        Event.objects.filter(pk=event.pk).update(private_expires_at=timezone.now()-timedelta(seconds=1))
        history=j.history(self.req(),self.ids[0],staff=True)['items'][0]
        self.assertTrue(history['is_redacted']);self.assertEqual(history['public_message'],'')
        self.assertNotIn('PRIVATE-INSPECTION',str(history));self.assertIsNone(history['evidence_reference'])
        from apps.core.tasks import prune_gradesubmit_events
        self.assertEqual(prune_gradesubmit_events(),1)
        event.refresh_from_db();self.assertEqual(event.internal_note,'');self.assertIsNone(event.evidence_reference)
        self.assertIn('declared-1',Journey.objects.get(submission_id=self.ids[0]).checks)
        self.assertEqual(j.prune_events(),0)

    def test_disabled_creation_and_invalid_configuration_do_not_create_fake_history(self):
        settings.POLICY['grading_journey']['enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.milestone,'REQUEST_RECEIVED')
        self.assertFalse(Command.objects.exists());self.assertFalse(Journey.objects.exists())


class GradeSubmitMultiCardTests(JourneyFixture,TestCase):
    def test_partial_card_inspection_does_not_advance_other_cards(self):
        # Build a real two-card intake with separate photo bindings for each card.
        from . import submissions, receipt_images
        cards=[dict(reference='declared-'+str(index),name='Card '+str(index),set_name='',number='',language='English',notes='',declared_value='80') for index in (1,2)]
        row=submissions.submit(self.req(self.owner),uuid.uuid4(),self.package.code,1,cards,'intake-v1',True)[0]
        row=submissions.review(self.req(self.warehouse),row['id'],1,'READY_TO_SEND','INTAKE_APPROVED','Actual intake approved.')[0]
        def image(kind,ref=''):
            return receipt_images.upload(self.req(self.warehouse),row['id'],uuid.uuid4(),2,kind,self.raw(),ref)[0]['id']
        date=timezone.now();values=dict(handover_method='DIRECT',received_at=date,package_condition='INTACT',label_note='',packing_list_present=False,
            document_notes='',package_image_id=image('PACKAGE'),label_image_id=None,packing_list_image_id=None,resolved_issues=[],resolution_note='',cards=[])
        for index in (1,2):
            ref='actual-'+str(index)
            values['cards'].append(dict(reference=ref,declared_reference='declared-'+str(index),name='Card '+str(index),set_name='',number='',language='English',notes='',condition='AS_DECLARED',identity_matches=True,
                front_image_id=image('FRONT',ref),back_image_id=image('BACK',ref)))
        receipt=receipts.record(self.req(self.warehouse),row['id'],uuid.uuid4(),2,values)[0]
        receipts.decide(self.req(self.owner),row['id'],receipt['id'],receipt['submission_revision'],'CONFIRM')
        id=row['id'];self.milestone('REQUEST_RECEIVED',id=id);self.milestone('CARDS_RECEIVED',id=id)
        self.milestone('CHECKING_CARD_INFORMATION','CARD',id,['declared-1'])
        self.error(ErrorCode.GRADING_JOURNEY_STATE,self.milestone,'WAITING_FOR_BATCH',id=id)
        self.assertEqual(Journey.objects.get(submission_id=id).cards,{'declared-1':'CHECKING_CARD_INFORMATION','declared-2':'CARDS_RECEIVED'})
        self.milestone('CHECKING_CARD_INFORMATION','CARD',id,['declared-2']);self.milestone('WAITING_FOR_BATCH',id=id)
        self.assertEqual(set(Journey.objects.get(submission_id=id).cards.values()),{'WAITING_FOR_BATCH'})
        self.batch=batches.create(self.req(),'two-card-journey',[id])[0]
        self.milestone('ADDED_TO_BATCH',id=id);self.milestone('PREPARING_DEPARTURE','OUTBOUND_BATCH',self.batch['id'])
        self.batch=self.dispatch(self.batch)
        for stage in ('ARRIVED_DESTINATION_COUNTRY','MOVING_DESTINATION_WAREHOUSE','DESTINATION_WAREHOUSE_RECEIVING'):
            self.milestone(stage,'OUTBOUND_BATCH',self.batch['id'])
        for ref in ('declared-1','declared-2'):self.milestone('VERIFYING_CARD_INFORMATION','CARD',id,[ref])
        for stage in ('PREPARING_DELIVERY_TO_GRADER','HANDING_OVER_TO_GRADER'):self.milestone(stage,'OUTBOUND_BATCH',self.batch['id'])
        self.batch=batches.progress(self.req(),self.batch['id'],uuid.uuid4(),self.batch['revision'],'DELIVERED',timezone.now(),'Actual grader receipt.')[0]
        for stage in ('GRADING_IN_PROGRESS','RECEIVING_GRADED_CARDS'):self.milestone(stage,'OUTBOUND_BATCH',self.batch['id'])
        self.manual_result(id,'LIST_FOR_SALE');self.milestone('RESULTS_READY',id=id)
        User.objects.filter(pk=self.owner.pk).update(role='SELLER')
        Store.objects.create(owner=self.owner,name='Two Card Store',slug='two-card-journey-store')
        self.enterContext(patch('apps.catalog.management.admin_query',return_value={'channel':dict(id='listing-channel',currencyCode='USD',isActive=True)}))
        for index in (1,2):
            offer=listings.offer(self.req(self.owner),id)
            request=listings.create(self.req(self.owner),id,'actual-'+str(index),uuid.uuid4(),offer['submission_revision'],offer['offer_digest'],'','125.50','USD','NEAR_MINT','ENGLISH',True)[0]
            listings.decide(self.req(),request['id'],uuid.uuid4(),request['revision'],'APPROVED',True,staff=True,message='Actual card checked.',evidence_reference=uuid.uuid4(),product_type_id='card-type')
            self.milestone('LISTING_HANDOFF','CARD',id,['declared-'+str(index)])
        self.milestone('JOURNEY_COMPLETED',id=id)
        self.milestone('VERIFYING_CARD_INFORMATION','CARD',id,['declared-1'],kind='CHECK_REQUIRED',reason='Recheck only the reported first card.')
        self.milestone('VERIFYING_CARD_INFORMATION','CARD',id,['declared-1'],kind='CHECK_RESOLVED',reason='The first card information was checked again.')
        self.milestone('JOURNEY_COMPLETED',id=id)
        self.assertEqual(j.detail(self.req(self.owner),id)['status'],'COMPLETED')
        self.assertEqual(set(Journey.objects.get(submission_id=id).cards.values()),{'JOURNEY_COMPLETED'})

    def test_queue_milestone_and_source_filters_keep_owner_scope(self):
        self.at_grader()
        self.assertEqual(j.listing(self.req(self.owner),milestone='RECEIVING_GRADED_CARDS',outbound_batch_id=self.batch['id'])['total_count'],1)
        self.assertEqual(j.listing(self.req(self.foreign),outbound_batch_id=self.batch['id'])['total_count'],0)
        self.milestone('VERIFYING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'],kind='CHECK_REQUIRED',reason='Actual follow-up inspection required.')
        self.assertEqual(j.listing(self.req(),staff=True,check_required=True)['total_count'],1)
        from .progress import overview
        self.assertTrue(overview(self.req(self.owner),self.ids[0])['journey']['cards'][0]['check_required'])


class GradeSubmitPublicationFailureTests(JourneyFixture,TestCase):
    def test_null_public_node_is_an_observation_but_transport_failure_is_not(self):
        request=self.listing_ready();id=self.ids[0]
        listings.decide(self.req(),request['id'],uuid.uuid4(),request['revision'],'APPROVED',True,staff=True,
            message='Actual request checked.',evidence_reference=uuid.uuid4(),product_type_id='card-type')
        product=ManagedProduct.objects.get();ManagedProduct.objects.filter(pk=product.pk).update(saleor_id='public-observation-test')
        with patch('apps.grading.journey_publication.saleor_query',return_value={'product':None}):
            publication.observe(self.req(),request['id'],uuid.uuid4(),product.revision,True)
        self.assertEqual(j.detail(self.req(self.owner),id)['cards'][0]['listing_state'],'NOT_PUBLIC_AT_OBSERVATION')
        before=Command.objects.count()
        with patch('apps.grading.journey_publication.saleor_query',side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.error(ErrorCode.UPSTREAM_NETWORK,publication.observe,self.req(),request['id'],uuid.uuid4(),product.revision,True)
        self.assertEqual(Command.objects.count(),before)

    def test_session_revoked_during_anonymous_read_cannot_record_an_observation(self):
        request=self.listing_ready()
        listings.decide(self.req(),request['id'],uuid.uuid4(),request['revision'],'APPROVED',True,staff=True,
            message='Actual request checked.',evidence_reference=uuid.uuid4(),product_type_id='card-type')
        product=ManagedProduct.objects.get();ManagedProduct.objects.filter(pk=product.pk).update(saleor_id='public-observation-test')
        def revoke(*args):
            User.objects.filter(pk=self.operator.pk).update(session_version=1)
            return {'product':{'id':'public-observation-test'}}
        with patch('apps.grading.journey_publication.saleor_query',side_effect=revoke):
            self.error(ErrorCode.AUTH_REQUIRED,publication.observe,self.req(),request['id'],uuid.uuid4(),product.revision,True)
        self.assertFalse(Event.objects.filter(kind='PUBLICATION_OBSERVED').exists())


class GradeSubmitNotificationTests(JourneyFixture,TestCase):
    def test_notification_is_atomic_owner_only_and_contains_no_internal_details(self):
        from apps.notifications.models import NotificationEvent, Notification, NotificationPreference
        from apps.notifications.services import dispatch
        settings.POLICY['notifications']['enabled']=True
        nonce=uuid.uuid4();preview=j.preview(self.req(),'SUBMISSION',self.ids[0],'REQUEST_RECEIVED')
        values=dict(scope_kind='SUBMISSION',scope_id=self.ids[0],milestone='REQUEST_RECEIVED',preview_digest=preview['preview_digest'],
            client_reference=nonce,occurred_at=timezone.now(),operations_confirmed=True,evidence_reference=uuid.uuid4(),
            public_message='The request was actually received.',internal_note='PRIVATE-GRADING-EVIDENCE')
        j.record(self.req(),**values);j.record(self.req(),**values)
        outbox=NotificationEvent.objects.get(category='GRADING')
        self.assertNotIn('PRIVATE-GRADING',outbox.body)
        dispatch();self.assertEqual(list(Notification.objects.filter(event=outbox).values_list('user_id',flat=True)),[self.owner.pk])
        NotificationPreference.objects.create(user=self.owner,category='GRADING',enabled=False)
        self.milestone('CARDS_RECEIVED');dispatch()
        self.assertEqual(Notification.objects.filter(user=self.owner,event__category='GRADING').count(),1)
        before=(Command.objects.count(),Event.objects.count(),NotificationEvent.objects.count())
        with patch('apps.notifications.grading_events.emit',side_effect=RuntimeError('Outbox failed')),self.assertRaises(RuntimeError):
            self.milestone('CHECKING_CARD_INFORMATION','CARD',self.ids[0],['declared-1'])
        self.assertEqual((Command.objects.count(),Event.objects.count(),NotificationEvent.objects.count()),before)

    def test_reading_with_creation_disabled_keeps_existing_journey_and_history(self):
        self.milestone('REQUEST_RECEIVED')
        settings.POLICY['grading_journey']['enabled']=False
        self.assertEqual(j.detail(self.req(self.owner),self.ids[0])['status'],'ACTIVE')
        self.assertEqual(j.history(self.req(self.owner),self.ids[0])['total_count'],1)
        self.error(ErrorCode.FEATURE_DISABLED,self.milestone,'CARDS_RECEIVED')
