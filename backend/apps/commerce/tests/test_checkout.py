# SPDX-License-Identifier: AGPL-3.0-only
"""Validate checkout preparation against the exact pinned SDL, without live Saleor."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import TestCase, Client
from graphql import build_schema, parse, validate, GraphQLError
from graphql.execution.values import get_variable_values
from apps.accounts.models import User, Address
from apps.commerce.models import CartLink
from apps.commerce import checkout
from apps.core.errors import DomainError, ErrorCode
from .test_cart import snapshot


def native_address():
    return dict(firstName='Alex', lastName='Collector', companyName='', streetAddress1='1 Test Street',
                streetAddress2='', city='London', cityArea='', postalCode='SW1A 1AA', country={'code':'GB'}, countryArea='', phone=None)


class CheckoutTests(TestCase):
    databases = {'default', 'activity'}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schema = build_schema((Path(__file__).parents[2] / 'catalog/tests/fixtures/saleor-3.23.44.graphql').read_text())

    def setUp(self):
        self.user = User.objects.create_user('checkout_owner', 'owner@example.test', None, display_name='Owner')
        self.other = User.objects.create_user('checkout_other', 'other@example.test', None, display_name='Other')
        self.address = Address.objects.create(user=self.user, recipient='Full display name', street_line1='1 Test Street',
            city='London', country='GB', postal_code='SW1A 1AA', delivery_note='Private local note')
        self.foreign = Address.objects.create(user=self.other, recipient='Other Person', street_line1='Secret Street', city='London', country='GB')
        self.link = CartLink.objects.create(user=self.user, checkout_id='private-checkout-capability', channel_slug=settings.SALEOR_CHANNEL)
        self.row = {**snapshot(), 'email':None, 'isShippingRequired':True,
                    'shippingAddress':None, 'billingAddress':None, 'delivery':None, 'problems':[]}
        self.deliveries = [dict(id='private-native-delivery-1', shippingMethod=dict(name='Tracked shipping', active=True,
                               price={'amount':'25000','currency':'VND'}, minimumDeliveryDays=2, maximumDeliveryDays=5))]
        self.calls = []
        self.step = 0
        self.client.force_login(self.user)
        self.provider = self.enterContext(patch('apps.commerce.checkout.saleor_query', side_effect=self.native))

    def native(self, document, variables):
        """Check every internal document/variable before returning a stateful provider result."""
        tree = parse(document)
        self.assertEqual(validate(self.schema, tree), [])
        parsed = get_variable_values(self.schema, tree.definitions[0].variable_definitions, variables)
        self.assertNotIsInstance(parsed, list)
        field = tree.definitions[0].selection_set.selections[0].name.value
        self.calls.append((field, deepcopy(variables)))
        self.assertEqual(variables['id'], self.link.checkout_id)
        if field == 'checkout':
            return {'checkout':deepcopy(self.row)}
        if field == 'deliveryOptionsCalculate':
            return {field:{'deliveries':deepcopy(self.deliveries), 'errors':[]}}
        if field == 'checkoutEmailUpdate':
            self.row['email'] = variables['email']
        elif field in ('checkoutShippingAddressUpdate', 'checkoutBillingAddressUpdate'):
            self.assertIn('saveAddress:false', document)
            self.assertNotIn('validationRules', document)
            self.assertNotIn('skipValidation', variables['address'])
            address = {**variables['address'], 'country':{'code':variables['address']['country']}}
            self.row['shippingAddress' if field == 'checkoutShippingAddressUpdate' else 'billingAddress'] = address
            if field == 'checkoutShippingAddressUpdate':
                self.row['delivery'] = None
        elif field == 'checkoutDeliveryMethodUpdate':
            method = next(item for item in self.deliveries if item['id'] == variables['delivery'])
            self.row['delivery'] = deepcopy(method)
            self.row['problems'] = []
        else:
            self.fail(field)
        self.step += 1
        self.row['updatedAt'] = (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=self.step)).isoformat()
        return {field:{'checkout':deepcopy(self.row), 'errors':[]}}

    def api(self, query, values=None, client=None):
        return (client or self.client).post('/graphql/', {'query':query, 'variables':values or {}}, content_type='application/json').json()

    def read(self):
        return self.api('{myCheckout{ok checkout{email shippingRequired detailsComplete missingFields preparationIssues selectedOptionId selectedOptionName shippingAddress{firstName lastName country streetAddress1} billingAddress{firstName country} cart{updatedAt totalPrice{gross{amount currency}}}} errors{code field params} warnings{code}}}')['data']['myCheckout']

    def email(self, value='buyer@example.test', updated=None):
        return self.api('mutation($v:String!,$t:DateTime!){setMyCheckoutEmail(email:$v,expectedUpdatedAt:$t){ok checkout{email cart{updatedAt}} errors{code field params}}}',
                        dict(v=value,t=updated or self.row['updatedAt']))['data']['setMyCheckoutEmail']

    def address_update(self, kind='SHIPPING', address=None, first='Alex', last='Collector', updated=None):
        return self.api('mutation($k:String!,$a:ID!,$first:String!,$last:String!,$t:DateTime!){setMyCheckoutAddress(kind:$k,addressId:$a,firstName:$first,lastName:$last,expectedUpdatedAt:$t){ok checkout{shippingAddress{firstName lastName streetAddress1 country} billingAddress{firstName lastName country} cart{updatedAt}} errors{code field params}}}',
            dict(k=kind,a=str(address or self.address.pk),first=first,last=last,t=updated or self.row['updatedAt']))['data']['setMyCheckoutAddress']

    def calculate(self):
        return self.api('mutation{calculateMyCheckoutDeliveryOptions{ok options{optionId name quotedPrice{amount currency} minimumDeliveryDays maximumDeliveryDays} errors{code field}}}')['data']['calculateMyCheckoutDeliveryOptions']

    def select(self, option, updated=None):
        return self.api('mutation($id:ID!,$t:DateTime!){selectMyCheckoutDelivery(optionId:$id,expectedUpdatedAt:$t){ok checkout{selectedOptionId selectedOptionName detailsComplete cart{updatedAt}} errors{code field}}}',
                        dict(id=option,t=updated or self.row['updatedAt']))['data']['selectMyCheckoutDelivery']

    def test_guests_foreign_accounts_and_missing_cart_cannot_target_capabilities(self):
        self.assertEqual(self.api('{myCheckout{ok errors{code}}}',client=Client())['data']['myCheckout']['errors'][0]['code'],'AUTH_REQUIRED')
        self.client.force_login(self.other)
        self.assertIsNone(self.read()['checkout'])
        self.assertEqual(self.email()['errors'][0]['code'], 'CHECKOUT_REQUIRED')
        self.provider.assert_not_called()
        response = self.api('mutation{setMyCheckoutEmail(email:"other@example.test",expectedUpdatedAt:"2026-01-01T00:00:00Z",checkoutId:"private"){ok}}')
        self.assertEqual(response['errors'][0]['extensions']['code'], 'PARAMETER_UNKNOWN')

    def test_complete_preparation_flow_never_creates_an_order_or_activity(self):
        with self.assertNumQueries(0, using='activity'):
            self.assertIn('EMAIL',self.read()['checkout']['missingFields'])
            self.assertTrue(self.email()['ok'])
            self.assertTrue(self.address_update()['ok'])
            self.assertTrue(self.address_update(kind='BILLING')['ok'])
            options = self.calculate()
            self.assertTrue(options['ok'], options)
            self.assertTrue(self.select(options['options'][0]['optionId'])['ok'])
            result = self.read()
        self.assertTrue(result['checkout']['detailsComplete'], result)
        self.assertEqual(result['checkout']['missingFields'], [])
        self.assertNotIn('private-', str(result))
        self.assertNotIn('private-', str(options))
        self.assertFalse(any('Complete' in field or 'Payment' in field for field, variables in self.calls))

    def test_email_is_explicit_normalized_and_noop_does_not_change_account(self):
        self.assertTrue(self.email('  PERSON@EXAMPLE.TEST ')['ok'])
        self.assertEqual(self.row['email'], 'person@example.test')
        before = self.step
        self.email('person@example.test')
        self.assertEqual(self.step, before)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'owner@example.test')
        self.assertFalse(self.user.email_verified)

    def test_foreign_address_and_invalid_input_fail_before_network(self):
        self.assertEqual(self.address_update(address=self.foreign.pk)['errors'][0]['code'], 'NOT_FOUND')
        for email in ('invalid', 'x'*255, 'bad\n@example.test'):
            self.assertEqual(self.email(email)['errors'][0]['code'], 'VALIDATION_INVALID')
        for first in ('', 'x'*151, 'bad\x00'):
            self.assertEqual(self.address_update(first=first)['errors'][0]['code'], 'VALIDATION_INVALID')
        self.assertEqual(self.address_update(kind='OTHER')['errors'][0]['code'], 'VALIDATION_INVALID')
        self.provider.assert_not_called()

    def test_names_are_not_guessed_and_source_book_is_not_rewritten(self):
        result = self.address_update(first='  Cafe\u0301  ',last='')
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['checkout']['shippingAddress']['firstName'], 'Café')
        sent = self.calls[-1][1]['address']
        self.assertEqual(sent['lastName'], '')
        self.assertNotIn('metadata', sent)
        self.assertNotIn('deliveryNote', sent)
        self.assertNotIn('Private local note', str(sent))
        self.address.refresh_from_db()
        self.assertEqual(self.address.recipient, 'Full display name')

    def test_country_enum_matches_exact_schema_and_bad_country_does_not_send_pii(self):
        self.assertEqual(checkout.COUNTRY_CODES, set(self.schema.get_type('CountryCode').values))
        self.address.country = 'ZZ'; self.address.save()
        result = self.address_update()
        self.assertEqual(result['errors'][0]['code'], 'CHECKOUT_ADDRESS_INVALID')
        self.assertEqual(result['errors'][0]['params'], {'addressField':'country'})
        self.provider.assert_not_called()

    def test_expired_cart_is_reported_without_recreation(self):
        self.provider.side_effect = None; self.provider.return_value = {'checkout':None}
        result = self.read()
        self.assertIsNone(result['checkout'])
        self.assertEqual(result['warnings'][0]['code'], 'CART_EXPIRED')
        self.assertEqual(self.email()['errors'][0]['code'], 'CHECKOUT_REQUIRED')
        self.link.refresh_from_db()
        self.assertEqual(self.link.checkout_id, 'private-checkout-capability')

    def test_channel_mismatch_and_feature_flag_block_network(self):
        self.link.channel_slug = 'other-channel'; self.link.save()
        self.assertEqual(self.read()['errors'][0]['code'], 'CART_CHANNEL_MISMATCH')
        policy = deepcopy(settings.POLICY); policy['checkout']['enabled'] = False
        with self.settings(POLICY=policy):
            self.assertEqual(self.email()['errors'][0]['code'], 'FEATURE_DISABLED')
        self.provider.assert_not_called()

    def test_stale_or_naive_timestamp_never_mutates(self):
        self.assertTrue(self.email()['ok'])
        self.assertEqual(self.email('next@example.test',updated='2026-01-01T00:00:00Z')['errors'][0]['code'], 'CONFLICT')
        self.assertEqual(self.email(updated='2026-01-01T00:00:00')['errors'][0]['code'], 'VALIDATION_INVALID')
        self.assertEqual(self.step,1)

    def test_options_need_address_and_empty_options_are_real_not_fake(self):
        self.assertEqual(self.calculate()['errors'][0]['code'], 'CHECKOUT_ADDRESS_INVALID')
        self.row['shippingAddress'] = native_address()
        self.deliveries = []
        self.assertEqual(self.calculate(), {'ok':True,'options':[],'errors':[]})
        self.row['isShippingRequired'] = False
        self.calls.clear()
        self.assertEqual(self.calculate()['options'], [])
        self.assertEqual([field for field, value in self.calls], ['checkout'])

    def test_quote_handle_is_bound_to_owner_cart_price_and_current_option(self):
        self.row['shippingAddress'] = native_address()
        option = self.calculate()['options'][0]['optionId']
        self.assertEqual(len(option),64)
        other_handle = checkout.handle(self.other,self.link,self.deliveries[0]['id'],self.deliveries[0]['shippingMethod']['price'])
        self.assertEqual(self.select(other_handle)['errors'][0]['code'], 'CHECKOUT_DELIVERY_UNAVAILABLE')
        self.deliveries[0]['shippingMethod']['price']['amount'] = '30000'
        self.assertEqual(self.select(option)['errors'][0]['code'], 'CHECKOUT_DELIVERY_UNAVAILABLE')
        self.assertFalse(any(field == 'checkoutDeliveryMethodUpdate' for field, value in self.calls))

    def test_quote_handle_uses_exact_amount_without_decimal_context_rounding(self):
        def token(amount):
            return checkout.handle(self.user,self.link,'delivery',{'amount':amount,'currency':'VND'})
        self.assertEqual(token('25000'),token('25000.00'))
        self.assertNotEqual(token('1234567890123456789012345678901'),token('1234567890123456789012345678902'))

    def test_selected_method_stale_and_stock_problems_never_look_complete(self):
        self.row.update(email='buyer@example.test',shippingAddress=native_address(),billingAddress=native_address(),delivery=deepcopy(self.deliveries[0]))
        for typename, reason in checkout.PROBLEMS.items():
            self.row['problems'] = [{'__typename':typename}]
            result = self.read()['checkout']
            self.assertFalse(result['detailsComplete'])
            self.assertIn(reason,result['preparationIssues'])

    def test_business_errors_are_sanitized_and_source_field_is_allowlisted(self):
        def native(document, variables):
            if 'checkoutShippingAddressUpdate' in document:
                return {'checkoutShippingAddressUpdate':{'checkout':None,'errors':[{'code':'INVALID','field':'postalCode','message':'private checkout and address'}]}}
            return self.native(document,variables)
        self.provider.side_effect = native
        result = self.address_update()
        self.assertEqual(result['errors'][0]['code'], 'CHECKOUT_ADDRESS_INVALID')
        self.assertEqual(result['errors'][0]['params'], {'addressField':'postalCode'})
        self.assertNotIn('private checkout', str(result))

    def test_unknown_problem_or_malformed_quote_is_an_error_not_empty_success(self):
        self.row['problems'] = [{'__typename':'UnknownProblem'}]
        self.assertEqual(self.read()['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')
        self.row.update(problems=[],shippingAddress=native_address())
        for bad in ('NaN','-1'):
            self.deliveries[0]['shippingMethod']['price']['amount'] = bad
            self.assertFalse(self.calculate()['ok'])
        self.deliveries[0]['shippingMethod']['price'] = {'amount':'100','currency':'USD'}
        self.assertEqual(self.calculate()['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')

    def test_network_failure_is_not_retried_or_reported_as_saved(self):
        self.provider.side_effect = DomainError(ErrorCode.UPSTREAM_NETWORK)
        result = self.email()
        self.assertFalse(result['ok'])
        self.assertEqual(result['errors'][0]['code'], 'UPSTREAM_NETWORK')
        self.provider.assert_called_once()

    def test_mismatched_private_identity_is_never_projected(self):
        self.row['id'] = 'another-private-checkout'
        self.row['email'] = 'private-other@example.test'
        result = self.read()
        self.assertEqual(result['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')
        self.assertNotIn('private-other',str(result))

    def test_calculation_failure_and_bounds_never_report_fake_empty_options(self):
        self.row['shippingAddress'] = native_address()
        policy = deepcopy(settings.POLICY); policy['checkout']['max_delivery_options'] = 1
        self.deliveries += [dict(id='private-native-delivery-2',shippingMethod=deepcopy(self.deliveries[0]['shippingMethod']))]
        with self.settings(POLICY=policy):
            result = self.calculate()
        self.assertFalse(result['ok'])
        self.assertIsNone(result['options'])
        def rejected(document,variables):
            if 'deliveryOptionsCalculate' in document:
                return {'deliveryOptionsCalculate':{'deliveries':[], 'errors':[{'code':'INVALID','field':'id','message':'private-credential'}]}}
            return self.native(document,variables)
        self.provider.side_effect = rejected
        result = self.calculate()
        self.assertFalse(result['ok'])
        self.assertNotIn('private-credential',str(result))

    def test_public_configuration_and_input_limits_are_exposed_without_pii(self):
        result = self.api('{publicConfig{checkoutPreparation{enabled emailMaxLength nameMaxLength maxDeliveryOptions}}}',client=Client())
        self.assertEqual(result['data']['publicConfig']['checkoutPreparation'],
                         {'enabled':True,'emailMaxLength':254,'nameMaxLength':150,'maxDeliveryOptions':50})

    def test_numeric_native_money_is_serialized_without_decimal_type_errors(self):
        for key in ('subtotalPrice','shippingPrice','totalPrice'):
            for part in ('net','gross'):
                self.row[key][part]['amount'] = 100
        result = self.read()
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['checkout']['cart']['totalPrice']['gross']['amount'],'100')
        self.row['shippingAddress'] = native_address()
        self.deliveries[0]['shippingMethod']['price']['amount'] = 25000
        result = self.calculate()
        self.assertEqual(result['options'][0]['quotedPrice']['amount'],'25000')

    def test_lost_write_response_can_be_reconciled_by_read_without_a_second_email_write(self):
        def lost(document, variables):
            value = self.native(document, variables)
            if 'checkoutEmailUpdate' in document:
                raise DomainError(ErrorCode.UPSTREAM_NETWORK)
            return value
        self.provider.side_effect = lost
        self.assertFalse(self.email()['ok'])
        self.provider.side_effect = self.native
        self.assertEqual(self.read()['checkout']['email'], 'buyer@example.test')
        self.assertTrue(self.email()['ok'])
        self.assertEqual(self.step,1)
