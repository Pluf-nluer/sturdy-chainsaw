# SPDX-License-Identifier: AGPL-3.0-only
"""Actual configuration review/publication stays distinct from fake financial bidding."""
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.test import TestCase
from apps.core.errors import ErrorCode
from . import plans, previews, simulation, test_previews as fixture
from .models import AuctionPlan, AuctionPlanEvent


class ManualAuctionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.AuctionPreviewTests.setUpTestData.__func__(cls)
        cls.admin.user_permissions.add(*Permission.objects.filter(content_type__app_label='auctions',codename__in=['review_manual_auction_plans','moderate_manual_auction_previews']))
    info=fixture.AuctionPreviewTests.info
    config=fixture.AuctionPreviewTests.config
    error=fixture.AuctionPreviewTests.error
    approved=fixture.AuctionPreviewTests.approved
    def setUp(self):
        fixture.AuctionPreviewTests.setUp(self);settings.POLICY['manual_operations']['enabled']=True
    def create(self,**values):return fixture.AuctionPreviewTests.create(self,mode='MANUAL',**values)
    def change(self,row,action,**values):return fixture.AuctionPreviewTests.change(self,row,action,mode='MANUAL',**values)
    def publish(self,row,**values):return fixture.AuctionPreviewTests.publish(self,row,mode='MANUAL',**values)
    def follow(self,row,**values):return fixture.AuctionPreviewTests.follow(self,row,mode='MANUAL',**values)
    def remove(self,row,staff=False,**values):return fixture.AuctionPreviewTests.remove(self,row,staff=staff,mode='MANUAL',**values)

    def test_actual_configuration_and_publication_outside_debug(self):
        with self.settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production'):
            plan=self.approved();publication,_=self.publish(plan)
            public=previews.detail(self.info(AnonymousUser()),publication['id'],mode='MANUAL')
        self.assertFalse(plan['is_demo']);self.assertEqual(plan['source'],'AUCTION_CONFIGURATION')
        self.assertFalse(public['is_demo']);self.assertEqual(public['approval_scope'],'CONFIGURATION_ONLY')
        for key in ('bidding_enabled','inventory_reserved','guarantee_verified'):self.assertFalse(public[key])
        self.assertNotIn('plan_id',public);self.assertNotIn('owner_id',public)

    def test_legacy_api_cannot_change_actual_plan(self):
        row,_=self.create()
        self.error(ErrorCode.WORKFLOW_MODE,fixture.AuctionPreviewTests.change,self,row,'SUBMIT')
        self.assertEqual(AuctionPlan.objects.get().revision,1)

    def test_canonical_api_cannot_promote_legacy_plan(self):
        row,_=fixture.AuctionPreviewTests.create(self)
        self.error(ErrorCode.WORKFLOW_MODE,self.change,row,'SUBMIT')
        self.assertTrue(plans.detail(self.info().context,row['id'])['is_demo'])

    def test_approval_requires_actual_permission_in_addition_to_common_scope(self):
        row,_=self.create();row,_=self.change(row,'SUBMIT')
        self.admin.user_permissions.remove(Permission.objects.get(content_type__app_label='auctions',codename='review_manual_auction_plans'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.change,row,'APPROVED')

    def test_explicit_confirmation_and_creation_gate(self):
        self.error(ErrorCode.OPERATION_ACK_REQUIRED,self.create,demo_accepted=False)
        settings.POLICY['manual_operations']['enabled']=False
        self.error(ErrorCode.FEATURE_DISABLED,self.create)
        self.assertTrue(fixture.AuctionPreviewTests.create(self)[0]['is_demo'])

    def test_actual_and_demo_public_discovery_are_separate(self):
        plan=self.approved();publication,_=self.publish(plan)
        self.assertEqual(previews.listing(self.info())['items'],[])
        self.assertEqual(len(previews.listing(self.info(),mode='MANUAL')['items']),1)
        self.error(ErrorCode.NOT_FOUND,previews.detail,self.info(),publication['id'])

    def test_actual_follows_withdrawal_and_history(self):
        row,_=self.publish(self.approved());follow,_=self.follow(row)
        self.assertEqual(previews.follows(self.info(self.buyer))['items'],[])
        self.assertFalse(previews.follows(self.info(self.buyer),mode='MANUAL')['items'][0]['preview']['is_demo'])
        self.error(ErrorCode.WORKFLOW_MODE,previews.unfollow,self.info(self.buyer).context,follow['id'])
        value,changed=previews.unfollow(self.info(self.buyer).context,follow['id'],mode='MANUAL')
        self.assertTrue(changed);self.assertFalse(value['active'])
        self.remove(row)
        self.error(ErrorCode.NOT_FOUND,previews.detail,self.info(),row['id'],mode='MANUAL')

    def test_moderation_requires_actual_permission_and_is_terminal(self):
        row,_=self.publish(self.approved())
        self.admin.user_permissions.remove(Permission.objects.get(content_type__app_label='auctions',codename='moderate_manual_auction_previews'))
        self.error(ErrorCode.AUTH_FORBIDDEN,self.remove,row,staff=True)
        self.admin.user_permissions.add(Permission.objects.get(content_type__app_label='auctions',codename='moderate_manual_auction_previews'))
        hidden,_=self.remove(row,staff=True);self.assertEqual(hidden['status'],'HIDDEN');self.assertFalse(hidden['is_demo'])

    def test_actual_plan_nonce_revision_and_audit_rollback(self):
        nonce=uuid.uuid4();values=self.config();first,_=self.create(client_reference=nonce,input=values)
        same,changed=self.create(client_reference=nonce,input=values);self.assertFalse(changed);self.assertEqual(same['id'],first['id'])
        self.error(ErrorCode.CONFLICT,self.change,first,'SUBMIT',expected_revision=9)
        with patch.object(AuctionPlanEvent.objects,'create',side_effect=RuntimeError('audit failure')):
            with self.assertRaises(RuntimeError):self.change(first,'SUBMIT')
        self.assertEqual(AuctionPlan.objects.get().status,'DRAFT')

    def test_actual_publication_cannot_be_used_as_simulator_source(self):
        row,_=self.publish(self.approved());settings.POLICY['auction_simulation']['enabled']=True
        with self.settings(DEBUG=True,FUZZY_PANCAKE_ENVIRONMENT='local'):
            self.error(ErrorCode.WORKFLOW_MODE,simulation.create,self.info(),row['id'],uuid.uuid4(),True)

    def test_graphql_canonical_creation_and_validation(self):
        from apps.core.schema import schema
        query='mutation($p:UUID!,$n:UUID!,$i:AuctionConfigurationInput!){createMyAuctionPlan(productId:$p,clientReference:$n,input:$i,operationsConfirmed:true){ok plan{isDemo source revision} errors{code}}}'
        import re
        values={re.sub(r'_([a-z])',lambda m:m[1].upper(),k):(v.isoformat() if hasattr(v,'isoformat') else v) for k,v in self.config().items()}
        result=schema.execute(query,variable_values={'p':str(self.product.pk),'n':str(uuid.uuid4()),'i':values},context_value=self.info().context)
        self.assertIsNone(result.errors);self.assertTrue(result.data['createMyAuctionPlan']['ok']);self.assertFalse(result.data['createMyAuctionPlan']['plan']['isDemo'])
