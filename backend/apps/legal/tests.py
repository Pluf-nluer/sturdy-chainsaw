# SPDX-License-Identifier: AGPL-3.0-only
"""Published text, stale consent, owner privacy, rollback and setup preservation."""
import copy
import io
import json
import uuid
from unittest.mock import patch
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import Client, TestCase, override_settings
from apps.accounts.models import User
from apps.accounts import services as accounts
from apps.core.errors import DomainError
from apps.fuzcake.models import Persona
from . import services as legal
from .content import collection, digest
from .models import DocumentVersion, Publication, PublicationChange, Registry, RegistrationAcceptance
from .test_support import policy_collection, prepare_policies


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], AUTH_RATE_LIMIT=100)
class PolicyTests(TestCase):
    def setUp(self):
        self.view, self.actor = prepare_policies()
        self.values = policy_collection()
        self.base='/api/legal/policies/'
        self.registration = dict(username='june_baker',display_name='June Baker',password='Registration-password-537!',
                                 email='june.baker@fuzcake.set',accept_terms=True,accept_privacy=True,legal_publication_id=self.view['id'])
        from django.test import RequestFactory
        self.request=RequestFactory().post('/graphql/')

    def register(self,**changes):
        return accounts.register(self.request,**{**self.registration,**changes})

    def changed(self):
        values=copy.deepcopy(self.values)
        for row in values['documents']:
            if row['slug']=='terms':
                row['version']='2026.11.22-v2'
                row['sections'][0]['paragraphs'].append('This is an additional condition in the revised collection.')
        return values

    def test_public_library_and_archived_text_never_accept_for_a_visitor(self):
        response=self.client.get(self.base)
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()['documents']),8)
        self.assertNotIn('created_by',str(response.json()))
        for document in response.json()['documents']:
            archived=self.client.get(self.base+document['slug']+'/versions/'+document['version']+'/').json()['document']
            self.assertEqual(archived,document)
        self.assertEqual(RegistrationAcceptance.objects.count(),0)
        self.assertEqual(self.client.post(self.base,{}).status_code,405)
        self.assertEqual(self.client.get(self.base+'unknown/').status_code,404)
        self.assertIn('no-store',response['Cache-Control'])

    def test_republish_is_idempotent_and_same_version_cannot_change_text(self):
        view,revision,changed=legal.publish(self.actor,self.values,'DEPLOYMENT',0)
        self.assertFalse(changed);self.assertEqual(view['id'],self.view['id']);self.assertEqual(revision,1)
        edited=copy.deepcopy(self.values);edited['documents'][0]['summary']='Different published wording.'
        with self.assertRaisesMessage(ValueError,'new version'):
            legal.publish(self.actor,edited,'DEPLOYMENT',1)
        self.assertEqual(Publication.objects.count(),1)
        self.assertEqual(PublicationChange.objects.count(),1)
        self.assertEqual(Registry.objects.get().revision,1)

    def test_new_version_preserves_archive_and_records_explicit_activation(self):
        new,revision,changed=legal.publish(self.actor,self.changed(),'DEPLOYMENT',1)
        self.assertTrue(changed);self.assertEqual(revision,2)
        original=next(d for d in self.view['documents'] if d['slug']=='terms')
        self.assertEqual(self.client.get(self.base+'terms/versions/'+original['version']+'/').json()['document'],original)
        self.assertEqual(self.client.get(self.base+'terms/').json()['document']['version'],'2026.11.22-v2')
        with self.assertRaises(DomainError):legal.publish(self.actor,self.values,'DEPLOYMENT',1)
        restored,revision,changed=legal.publish(self.actor,self.values,'DEPLOYMENT',2)
        self.assertEqual(restored['id'],self.view['id']);self.assertEqual(revision,3)
        self.assertEqual(PublicationChange.objects.count(),3)

    def test_registration_keeps_exact_documents_without_login_or_verified_contact(self):
        user=self.register()
        row=RegistrationAcceptance.objects.get(user=user)
        self.assertEqual(str(row.publication_id),self.view['id'])
        self.assertEqual(row.terms.slug,'terms');self.assertEqual(row.privacy.slug,'privacy')
        self.assertEqual(row.accepted_at,user.terms_accepted_at);self.assertEqual(row.accepted_at,user.privacy_accepted_at)
        self.assertEqual(user.role,'CUSTOMER');self.assertFalse(user.is_staff);self.assertFalse(user.email_verified)
        self.assertNotIn('_auth_user_id',self.client.session)
        receipt=legal.acceptance_view(row)
        legal.publish(self.actor,self.changed(),'DEPLOYMENT',1)
        row.refresh_from_db();self.assertEqual(legal.acceptance_view(row),receipt)

    def test_stale_or_missing_collection_never_creates_account_or_acceptance(self):
        legal.publish(self.actor,self.changed(),'DEPLOYMENT',1)
        for reference in (self.view['id'],str(uuid.uuid4()),None):
            with self.assertRaises(DomainError):self.register(legal_publication_id=reference)
        self.assertFalse(User.objects.filter(username='june_baker').exists())
        self.assertEqual(RegistrationAcceptance.objects.count(),0)
        with self.assertRaises(DomainError):self.register(accept_terms=False)
        with self.assertRaises(DomainError):self.register(accept_privacy=False)

    def test_acceptance_failure_rolls_back_user_and_timestamps(self):
        with patch.object(RegistrationAcceptance.objects,'create',side_effect=RuntimeError('Receipt failure')):
            with self.assertRaises(RuntimeError):self.register()
        self.assertFalse(User.objects.filter(username='june_baker').exists())
        self.assertEqual(RegistrationAcceptance.objects.count(),0)

    def test_private_receipt_belongs_to_session_and_legacy_accounts_have_no_invented_record(self):
        owner=self.register()
        other=User.objects.create_user('other_reader','alex.bennett@fuzcake.set',None,display_name='Alex Bennett')
        self.client.force_login(owner)
        response=self.client.get('/api/legal/acceptance/?user='+str(other.pk))
        self.assertEqual(response.json()['acceptance']['publicationId'],self.view['id'])
        self.assertIn('private',response['Cache-Control'])
        self.client.force_login(other)
        self.assertIsNone(self.client.get('/api/legal/acceptance/').json()['acceptance'])
        self.client.logout();self.assertEqual(self.client.get('/api/legal/acceptance/').status_code,401)

    def test_corrupted_published_content_fails_closed(self):
        row=DocumentVersion.objects.get(slug='terms')
        altered=copy.deepcopy(row.content);altered['title']='Altered without a new version'
        DocumentVersion.objects.filter(pk=row.pk).update(content=altered)
        self.assertEqual(self.client.get(self.base).status_code,503)
        self.assertEqual(self.client.get(self.base+'terms/versions/'+row.version+'/').status_code,503)
        with self.assertRaises(DomainError):self.register()
        self.assertFalse(User.objects.filter(username='june_baker').exists())

    def test_permission_active_role_and_fuzcake_boundary_are_enforced(self):
        member=User.objects.create_user('policy_member','member@fuzcake.set',None,display_name='Policy Member')
        member.user_permissions.add(Permission.objects.get(content_type__app_label='legal',codename='publish_policies'))
        with self.assertRaises(DomainError):legal.publish(member,self.values,'DEPLOYMENT',1)
        role_only = User.objects.create_user('role_only_publisher','role.publisher@fuzcake.set',None,
                                             display_name='Role Publisher',role='ADMIN')
        with self.assertRaises(DomainError):legal.publish(role_only,self.changed(),'DEPLOYMENT',1)
        User.objects.filter(pk=self.actor.pk).update(is_active=False)
        with self.assertRaises(DomainError):legal.publish(self.actor,self.changed(),'DEPLOYMENT',1)
        User.objects.filter(pk=self.actor.pk).update(is_active=True)
        User.objects.filter(pk=self.actor.pk).update(is_local_admin=True)
        with override_settings(FUZZY_PANCAKE_ENVIRONMENT='production',DEBUG=False):
            with self.assertRaises(DomainError):legal.publish(self.actor,self.changed(),'DEPLOYMENT',1)
        User.objects.filter(pk=self.actor.pk).update(is_local_admin=False)
        Persona.objects.create(user=self.actor,index=200)
        with override_settings(FUZCAKE_ENABLED=True):
            with self.assertRaises(DomainError):legal.publish(self.actor,self.values,'DEPLOYMENT',1)

    def test_complete_collection_validation_and_atomic_activation(self):
        bad=copy.deepcopy(self.values);bad['documents']=[d for d in bad['documents'] if d['slug']!='privacy']
        with self.assertRaises(ValueError):legal.publish(self.actor,bad,'DEPLOYMENT',1)
        bad=self.changed();bad['documents'][-1]['effectiveOn']='2099-01-01'
        with self.assertRaises(ValueError):legal.publish(self.actor,bad,'DEPLOYMENT',1)
        with patch.object(PublicationChange.objects,'create',side_effect=RuntimeError('Audit failure')):
            with self.assertRaises(RuntimeError):legal.publish(self.actor,self.changed(),'DEPLOYMENT',1)
        self.assertEqual(Registry.objects.get().revision,1)
        self.assertFalse(DocumentVersion.objects.filter(version='2026.11.22-v2').exists())
        minimal=copy.deepcopy(self.values)
        minimal['documents']=[d for d in minimal['documents'] if d['slug'] in ('terms','privacy')]
        view,revision,changed=legal.publish(self.actor,minimal,'DEPLOYMENT',1)
        self.assertTrue(changed);self.assertEqual(revision,2)
        self.assertEqual({d['slug'] for d in view['documents']},{'terms','privacy'})

    def test_registration_graphql_requires_collection_and_csrf_and_cannot_grant_role(self):
        query='mutation($p:UUID!){register(username:"graphql_buyer",displayName:"Morgan Lewis",password:"Registration-password-537!",email:"morgan.lewis@fuzcake.set",acceptTerms:true,acceptPrivacy:true,legalPublicationId:$p){ok user{role emailVerified} errors{code field}}}'
        browser=Client(enforce_csrf_checks=True)
        body=json.dumps({'query':query,'variables':{'p':self.view['id']}})
        self.assertEqual(browser.post('/graphql/',body,content_type='application/json').status_code,403)
        csrf=browser.get('/auth/csrf/').json()['csrfToken']
        result=browser.post('/graphql/',body,content_type='application/json',HTTP_X_CSRFTOKEN=csrf).json()['data']['register']
        self.assertTrue(result['ok']);self.assertEqual(result['user'],{'role':'CUSTOMER','emailVerified':False})
        self.assertEqual(RegistrationAcceptance.objects.count(),1)

    def test_scope_change_does_not_replace_private_historical_receipt(self):
        user=self.register();self.client.force_login(user)
        before=self.client.get('/api/legal/acceptance/').json()
        with override_settings(FUZCAKE_ENABLED=True):
            self.assertEqual(self.client.get(self.base).status_code,503)
            self.assertEqual(self.client.get('/api/legal/acceptance/').json(),before)

    @override_settings(FUZCAKE_ENABLED=True)
    def test_fuzcake_setup_preserves_custom_collection_and_does_not_create_consent(self):
        Persona.objects.create(index=200,user=self.actor)
        output=io.StringIO()
        call_command('seed_fuzcake_policies',yes=True,stdout=output)
        registry=Registry.objects.get(scope='FUZCAKE')
        self.assertEqual(registry.current.documents.count(),8)
        self.assertEqual(registry.current.origin,'FUZCAKE_SETUP')
        self.assertEqual(PublicationChange.objects.get(registry=registry).origin,'FUZCAKE_SETUP')
        self.assertEqual(RegistrationAcceptance.objects.count(),0)
        values=policy_collection('FUZCAKE')
        values['documents'][0]['version']='operator-choice-v2'
        values['documents'][0]['summary']='The operator chose this wording for the experience.'
        legal.publish(self.actor,values,'FUZCAKE',registry.revision)
        registry.refresh_from_db();current=registry.current_id
        call_command('seed_fuzcake_policies',yes=True,stdout=output)
        registry.refresh_from_db();self.assertEqual(registry.current_id,current)
        self.assertEqual(RegistrationAcceptance.objects.count(),0)
        with self.assertRaises(CommandError):call_command('seed_fuzcake_policies',yes=False,stdout=output)
