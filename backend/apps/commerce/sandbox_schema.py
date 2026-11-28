# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit owner sandbox payment initiation and private observation history."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from . import sandbox_payments as sandbox


class SandboxPaymentType(graphene.ObjectType):
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    reference=graphene.String(required=True)
    provider=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    status=graphene.String(required=True)
    amount=graphene.Field(Money,required=True)
    created_at=graphene.DateTime(required=True)
    expires_at=graphene.DateTime(required=True)
    expired=graphene.Boolean(required=True)
    callback_at=graphene.DateTime()
    paid_at=graphene.DateTime()
    response_code=graphene.String()
    transaction_status=graphene.String()
    bank_code=graphene.String()
    payment_url=graphene.String()


class SandboxQuery(graphene.ObjectType):
    my_sandbox_payments=graphene.List(graphene.NonNull(SandboxPaymentType),order_id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_my_sandbox_payments(root,info,**values):return sandbox.listing(info.context,**values)


class StartVnpaySandboxPayment(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_order_updated_at=graphene.DateTime(required=True)
        demo_accepted=graphene.Boolean(required=True)
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    payment=graphene.Field(SandboxPaymentType)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            payment,changed=sandbox.start(info.context,**values)
            return StartVnpaySandboxPayment(ok=True,changed=changed,payment=payment,errors=[])
        except DomainError as error:return StartVnpaySandboxPayment(ok=False,changed=False,payment=None,errors=[error.as_dict()])


class SandboxMutation(graphene.ObjectType):
    start_my_vnpay_sandbox_payment=StartVnpaySandboxPayment.Field()
