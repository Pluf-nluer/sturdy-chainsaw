# SPDX-License-Identifier: AGPL-3.0-only
"""Fuzcake is an email account identity, never an extra role or implicit federation."""
import json
from pathlib import Path
from django.conf import settings
from django.test import TestCase,override_settings
from apps.accounts.models import User
from apps.legal.test_support import prepare_policies
from apps.fuzcake.models import Persona,Wallet

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],AUTH_RATE_LIMIT=100)
class PlatformAccountTests(TestCase):
    def metadata(self):
        return self.client.post('/graphql/',{'query':'{publicConfig{accountLabel registration{emailRequired} catalogBrowsing{defaultPageSize maxPageSize searchMaxLength}}}'},content_type='application/json').json()['data']['publicConfig']

    @override_settings(FUZCAKE_ENABLED=True)
    def test_email_is_required_without_creating_a_new_role_persona_or_wallet(self):
        publication,_=prepare_policies('FUZCAKE')
        query='mutation($email:String,$p:UUID!){register(username:"new_collector",displayName:"Alex Bennett",password:"Collector-password-537!",email:$email,phoneNumber:"+84901234567",acceptTerms:true,acceptPrivacy:true,legalPublicationId:$p){ok user{role emailVerified} errors{field code}}}'
        missing=self.client.post('/graphql/',{'query':query,'variables':{'p':publication['id']}},content_type='application/json').json()['data']['register']
        self.assertFalse(missing['ok']);self.assertEqual(missing['errors'][0]['field'],'email');self.assertFalse(User.objects.filter(username='new_collector').exists())
        created=self.client.post('/graphql/',{'query':query,'variables':{'p':publication['id'],'email':'new.collector@fuzcake.set'}},content_type='application/json').json()['data']['register']
        self.assertEqual(created['user'],{'role':'CUSTOMER','emailVerified':False})
        user=User.objects.get(username='new_collector');self.assertFalse(Persona.objects.filter(user=user).exists());self.assertFalse(Wallet.objects.filter(user=user).exists())
        self.assertEqual(self.metadata()['accountLabel'],'fuzcake account');self.assertTrue(self.metadata()['registration']['emailRequired'])

    @override_settings(FUZCAKE_ENABLED=False)
    def test_bootstrap_keeps_generic_identity_and_existing_phone_registration_policy(self):
        self.assertEqual(self.metadata()['accountLabel'],'Platform account')
        self.assertEqual(self.metadata()['registration']['emailRequired'],settings.POLICY['accounts']['registration']['email_verification_required'])
        self.assertEqual(self.metadata()['catalogBrowsing']['searchMaxLength'],settings.CATALOG_SEARCH_MAX_LENGTH)

    def test_reusable_descriptor_separates_roles_from_future_federation(self):
        directory=settings.BASE_DIR/'fuzcake-data'
        if not directory.is_dir():directory=settings.BASE_DIR.parent/'fuzcake-data'
        descriptor=json.loads((directory/'catalog/account-types.json').read_text())
        self.assertEqual(descriptor['owner'],'rango-udi');self.assertEqual(descriptor['license'],'CC-BY-4.0')
        people=json.loads((directory/'catalog/personas.json').read_text())['personas']
        self.assertEqual(len(people),200);self.assertEqual(len({p['id'] for p in people}),200)
        self.assertTrue(all(p['account_type']=='fuzcake-account' for p in people))
        from apps.fuzcake.accounts import people as seed_people
        self.assertEqual({p['email'] for p in people},{p['email'] for p in seed_people()})
        account=descriptor['account_types'][0];self.assertEqual(account['id'],'fuzcake-account');self.assertTrue(account['email_required'])
        self.assertEqual(account['roles'],['Customer','Seller','Admin']);self.assertEqual(account['current_federation_status'],'not-implemented')
