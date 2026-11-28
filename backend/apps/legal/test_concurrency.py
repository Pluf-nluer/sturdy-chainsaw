# SPDX-License-Identifier: AGPL-3.0-only
"""PostgreSQL checks for activation CAS and the registration/publication boundary."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection,connections
from django.test import RequestFactory,TransactionTestCase,override_settings
from apps.accounts.models import User
from apps.accounts.services import register
from apps.core.errors import DomainError
from .models import Registry,Publication,PublicationChange,RegistrationAcceptance
from .services import publish
from .test_support import prepare_policies,policy_collection


@skipUnless(connection.vendor=='postgresql','PostgreSQL row locks are required.')
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],AUTH_RATE_LIMIT=100,FUZCAKE_ENABLED=False)
class PolicyConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.initial,self.actor=prepare_policies()

    def revised(self,version):
        result=policy_collection()
        for doc in result['documents']:
            if doc['slug']=='terms':doc['version']=version;doc['summary']='Updated conditions for this policy collection.'
        return result

    def test_simultaneous_activations_do_not_overwrite_the_winner(self):
        second_actor = User.objects.create_user('second_publisher','second.publisher@fuzcake.set',None,
                            display_name='Second Publisher',role='ADMIN',is_superuser=True)
        barrier=Barrier(2)
        def activate(values):
            actor_id, version = values
            try:
                actor=User.objects.get(pk=actor_id);barrier.wait(timeout=10)
                try:return publish(actor,self.revised(version),'DEPLOYMENT',1)[0]['id']
                except DomainError:return 'CONFLICT'
            finally:connections.close_all()
        # Different actors avoid serializing on the same user row: the shared
        # registry and its revision must protect this activation boundary.
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(activate,[(self.actor.pk,'concurrent-v2'),(second_actor.pk,'concurrent-v3')]))
        self.assertEqual(results.count('CONFLICT'),1)
        self.assertEqual(Registry.objects.get().revision,2)
        self.assertEqual(PublicationChange.objects.count(),2)
        self.assertEqual(Publication.objects.count(),2)

    def test_registration_either_keeps_the_read_version_or_rejects_a_stale_choice(self):
        barrier=Barrier(2)
        def signup():
            try:
                barrier.wait(timeout=10)
                try:
                    return register(RequestFactory().post('/graphql/'),username='concurrent_buyer',display_name='June Baker',
                        email='june.baker@fuzcake.set',password='Registration-password-537!',accept_terms=True,accept_privacy=True,
                        legal_publication_id=self.initial['id']).pk
                except DomainError:return None
            finally:connections.close_all()
        def activate():
            try:
                actor=User.objects.get(pk=self.actor.pk);barrier.wait(timeout=10)
                return publish(actor,self.revised('concurrent-v2'),'DEPLOYMENT',1)
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            future=pool.submit(signup);other=pool.submit(activate);user_id=future.result(timeout=20);other.result(timeout=20)
        if user_id:
            acceptance=RegistrationAcceptance.objects.get(user_id=user_id)
            self.assertEqual(str(acceptance.publication_id),self.initial['id'])
            self.assertEqual(acceptance.terms.version,'2026.11.22-v1')
        else:
            self.assertFalse(User.objects.filter(username='concurrent_buyer').exists())
            self.assertFalse(RegistrationAcceptance.objects.exists())
        self.assertEqual(Registry.objects.get().revision,2)
