# SPDX-License-Identifier: AGPL-3.0-only
"""Private pagination, optimistic edits and checkout-independent defaults."""
import copy
from datetime import timedelta
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.core import signing
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts import address_book, services
from apps.accounts.models import Address, User
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AddressBookTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('amber', 'amber@orchard.test', 'Orchard-password-893!', display_name='Amber Lane')
        self.other = User.objects.create_user('cedric', 'cedric@orchard.test', 'Orchard-password-893!', display_name='Cedric Moss')
        self.req = SimpleNamespace(user=self.owner)
        self.values = dict(recipient='Amber Lane', street_line1='18 Tophat Street', city='Orchard', country='VN')
        self.rows = [Address.objects.create(user=self.owner, label=label, is_default=i==2, **self.values) for i,label in enumerate(('Home','Studio','Weekend'))]
        self.foreign = Address.objects.create(user=self.other, label='Hidden studio', is_default=True, **{**self.values,'country':'US'})

    def error(self, code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:operation(*args, **kwargs)
        self.assertEqual(caught.exception.code,code)

    def test_all_sort_pages_counts_and_independent_default(self):
        for order,expected in [('DEFAULT_FIRST',[self.rows[2].pk,self.rows[0].pk,self.rows[1].pk]),('NEWEST',[r.pk for r in reversed(self.rows)]),('OLDEST',[r.pk for r in self.rows])]:
            seen=[];after=None
            while True:
                page=address_book.page(self.req,first=1,after=after,order=order)
                self.assertEqual(page['total_count'],3)
                self.assertEqual(page['default_address'].pk,self.rows[2].pk)
                seen.extend(r.pk for r in page['addresses'])
                if not page['has_next_page']:break
                after=page['end_cursor']
            self.assertEqual(seen,expected)
        page=address_book.page(self.req,search='studio',country='vn',is_default=False)
        self.assertEqual([r.pk for r in page['addresses']],[self.rows[1].pk])
        self.assertEqual(page['total_count'],1)
        self.assertEqual(page['default_address'].pk,self.rows[2].pk)
        self.assertEqual(address_book.page(self.req,country='US')['total_count'],0)

    def test_cursor_is_owner_filter_sort_and_credential_bound(self):
        token=address_book.page(self.req,first=1)['end_cursor']
        value=signing.loads(token,salt=address_book.CURSOR_SALT)
        self.assertEqual(set(value),{'version','scope','id','default'})
        self.assertNotIn(self.owner.password,str(value));self.assertNotIn('Tophat',str(value))
        for request,values in [(SimpleNamespace(user=self.other),{}),(self.req,{'search':'Studio'}),(self.req,{'order':'NEWEST'}),(self.req,{'is_default':False}),(self.req,{'country':'VN'})]:
            self.error(ErrorCode.CONFLICT,address_book.page,request,after=token,**values)
        self.error(ErrorCode.CONFLICT,address_book.page,self.req,after=token+'broken')
        self.error(ErrorCode.CONFLICT,address_book.page,self.req,after='')
        self.owner.set_password('Changed-password-284!');self.owner.save(update_fields=['password'])
        self.error(ErrorCode.CONFLICT,address_book.page,self.req,after=token)

    def test_limits_invalid_input_and_read_only_queries(self):
        policy=copy.deepcopy(self.settings_policy());policy['catalog'].update(default_page_size=1,max_page_size=2)
        with override_settings(POLICY=policy,CATALOG_SEARCH_MAX_LENGTH=4):
            self.assertEqual(len(address_book.page(self.req)['addresses']),1)
            for values in ({'first':0},{'first':3},{'order':None},{'search':'abcde'},{'search':'bad\x00'},{'country':'VNN'},{'is_default':1}):
                self.error(ErrorCode.VALIDATION_INVALID,address_book.page,self.req,**values)
        with CaptureQueriesContext(connection) as queries:address_book.page(self.req,search='Tophat')
        self.assertTrue(queries)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for q in queries))

    @staticmethod
    def settings_policy():
        from django.conf import settings
        return settings.POLICY

    def test_guest_foreign_inactive_and_stale_credentials(self):
        self.error(ErrorCode.AUTH_REQUIRED,address_book.page,SimpleNamespace(user=AnonymousUser()))
        self.error(ErrorCode.NOT_FOUND,address_book.get,self.req,self.foreign.pk)
        self.error(ErrorCode.NOT_FOUND,address_book.get,self.req,999999)
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        for operation,args in ((address_book.page,()),(services.save_address,()),(services.delete_address,(self.rows[0].pk,))):
            self.error(ErrorCode.AUTH_REQUIRED,operation,self.req,*args)
        User.objects.filter(pk=self.owner.pk).update(is_active=True,password=self.other.password)
        # Change the actual credential, not only account identity or display name.
        self.other.set_password('Other-password-482!');self.other.save(update_fields=['password'])
        User.objects.filter(pk=self.owner.pk).update(password=self.other.password)
        self.error(ErrorCode.AUTH_REQUIRED,services.delete_address,self.req,self.rows[0].pk)

    def test_default_switch_invalidates_old_revision_and_rolls_back_invalid_edit(self):
        current=self.rows[2];old_stamp=current.updated_at
        services.save_address(self.req,address_id=self.rows[0].pk,expected_updated_at=self.rows[0].updated_at,is_default=True)
        current.refresh_from_db();self.assertFalse(current.is_default);self.assertNotEqual(current.updated_at,old_stamp)
        self.error(ErrorCode.CONFLICT,services.save_address,self.req,address_id=current.pk,expected_updated_at=old_stamp,label='Stale change')
        self.error(ErrorCode.CONFLICT,services.delete_address,self.req,current.pk,expected_updated_at=old_stamp)
        self.error(ErrorCode.VALIDATION_INVALID,services.save_address,self.req,address_id=current.pk,is_default=True,recipient='')
        self.assertEqual(Address.objects.get(user=self.owner,is_default=True).pk,self.rows[0].pk)
        self.assertEqual(Address.objects.get(pk=current.pk).recipient,'Amber Lane')
        services.delete_address(self.req,self.rows[0].pk)
        self.assertIsNone(address_book.page(self.req)['default_address'])

    def test_optional_guard_and_historical_snapshots_are_not_changed(self):
        row=self.rows[0]
        self.error(ErrorCode.VALIDATION_INVALID,services.save_address,self.req,address_id=row.pk,expected_updated_at=timezone.now().replace(tzinfo=None),label='Other')
        services.save_address(self.req,address_id=row.pk,expected_updated_at=None,label='Other')
        row.refresh_from_db()
        self.assertEqual(row.label,'Other')
        self.assertEqual(Address.objects.filter(user=self.owner,is_default=True).count(),1)
        # Address services perform no native I/O; they only change local entries.
        with CaptureQueriesContext(connection) as queries:services.delete_address(self.req,row.pk,expected_updated_at=row.updated_at)
        self.assertFalse(any('commerce_' in q['sql'] for q in queries))

    def test_graphql_full_book_detail_and_guarded_default_command(self):
        query='query($after:String){addressBook(first:1,after:$after){addresses{id label} totalCount hasNextPage endCursor defaultAddress{id}}}'
        result=schema.execute(query,context_value=self.req)
        self.assertFalse(result.errors)
        book=result.data['addressBook'];self.assertEqual(book['totalCount'],3);self.assertTrue(book['hasNextPage'])
        result=schema.execute('query($id:Int!){myAddress(id:$id){id recipient} addresses(first:1){id}}',variable_values={'id':self.rows[0].pk},context_value=self.req)
        self.assertFalse(result.errors);self.assertEqual(result.data['myAddress']['recipient'],'Amber Lane')
        mutation='mutation($id:Int!,$stamp:DateTime){setDefaultAddress(id:$id,expectedUpdatedAt:$stamp){ok errors{code field}}}'
        variables={'id':self.rows[0].pk,'stamp':self.rows[0].updated_at.isoformat()}
        result=schema.execute(mutation,variable_values=variables,context_value=self.req)
        self.assertFalse(result.errors);self.assertTrue(result.data['setDefaultAddress']['ok'])
        result=schema.execute(mutation,variable_values=variables,context_value=self.req)
        self.assertEqual(result.data['setDefaultAddress']['errors'][0]['code'],'CONFLICT')
        result=schema.execute('mutation($id:Int!){deleteAddress(id:$id){ok errors{code}}}',variable_values={'id':self.foreign.pk},context_value=self.req)
        self.assertEqual(result.data['deleteAddress']['errors'][0]['code'],'NOT_FOUND')
        self.assertTrue(Address.objects.filter(pk=self.foreign.pk,is_default=True).exists())

    def test_all_account_roles_and_http_csrf_boundary(self):
        from django.test import Client
        import json
        for role in ('CUSTOMER','SELLER','ADMIN'):
            User.objects.filter(pk=self.owner.pk).update(role=role)
            self.assertEqual(address_book.page(self.req)['total_count'],3)
        client=Client(enforce_csrf_checks=True);client.force_login(self.owner)
        query='mutation($id:Int!){setDefaultAddress(id:$id){ok errors{code}}}'
        response=client.post('/graphql/',json.dumps({'query':query,'variables':{'id':self.rows[0].pk}}),content_type='application/json')
        self.assertEqual(response.status_code,403)
        self.assertEqual(Address.objects.get(user=self.owner,is_default=True).pk,self.rows[2].pk)

    def test_fuzcake_profile_gate_is_rechecked_on_reads_and_writes(self):
        from apps.fuzcake.models import Persona
        Persona.objects.create(index=1,user=self.owner)
        with override_settings(FUZCAKE_ENABLED=True):
            self.assertEqual(address_book.page(self.req)['total_count'],3)
            services.save_address(self.req,address_id=self.rows[0].pk,label='Orchard Home')
        with override_settings(FUZCAKE_ENABLED=False):
            self.error(ErrorCode.AUTH_REQUIRED,address_book.page,self.req)
            self.error(ErrorCode.AUTH_REQUIRED,services.save_address,self.req,address_id=self.rows[0].pk,label='Blocked edit')
            self.error(ErrorCode.AUTH_REQUIRED,services.delete_address,self.req,self.rows[0].pk)
        self.assertEqual(Address.objects.get(pk=self.rows[0].pk).label,'Orchard Home')
