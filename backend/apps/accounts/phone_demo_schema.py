# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit demo phone state and owner-only simulated SMS; no real verification claim."""
import graphene
from apps.core.errors import DomainError
from .schema import IssueType
from . import phone_demo


class PhoneDemoChallenge(graphene.ObjectType):
    id=graphene.UUID(required=True)
    client_reference=graphene.UUID(required=True)
    status=graphene.String(required=True)
    phone_masked=graphene.String(required=True)
    expires_at=graphene.DateTime(required=True)
    created_at=graphene.DateTime(required=True)
    verified_at=graphene.DateTime()
    attempts_remaining=graphene.Int(required=True)
    digits=graphene.Int(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    real_sms_sent=graphene.Boolean(required=True)


class PhoneDemoState(graphene.ObjectType):
    phone_present=graphene.Boolean(required=True)
    real_phone_verified=graphene.Boolean(required=True)
    demo_phone_verified=graphene.Boolean(required=True)
    demo_verified_at=graphene.DateTime()
    demo_expires_at=graphene.DateTime()
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    challenge=graphene.Field(PhoneDemoChallenge)


class DemoSmsMessage(graphene.ObjectType):
    challenge_id=graphene.UUID(required=True)
    phone_masked=graphene.String(required=True)
    code=graphene.String(required=True)
    message=graphene.String(required=True)
    expires_at=graphene.DateTime(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    real_sms_sent=graphene.Boolean(required=True)


class PhoneDemoQuery(graphene.ObjectType):
    my_demo_phone_verification=graphene.Field(PhoneDemoState,required=True)
    my_demo_sms_message=graphene.Field(DemoSmsMessage,challenge_id=graphene.UUID(required=True))
    @staticmethod
    def resolve_my_demo_phone_verification(root,info):return phone_demo.status(info.context)
    @staticmethod
    def resolve_my_demo_sms_message(root,info,**values):return phone_demo.inbox(info.context,**values)


class PhoneDemoOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    challenge=graphene.Field(PhoneDemoChallenge)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,request,**values):
    try:
        challenge,changed=fn(request,**values)
        return PhoneDemoOperation(ok=True,changed=changed,challenge=challenge,errors=[])
    except DomainError as error:return PhoneDemoOperation(ok=False,changed=False,challenge=None,errors=[error.as_dict()])


class RequestDemoPhoneVerification(graphene.Mutation):
    class Arguments:
        client_reference=graphene.UUID(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PhoneDemoOperation
    @staticmethod
    def mutate(root,info,**values):return execute(phone_demo.request_code,info.context,**values)


class VerifyDemoPhoneCode(graphene.Mutation):
    class Arguments:
        challenge_id=graphene.UUID(required=True)
        code=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
    Output=PhoneDemoOperation
    @staticmethod
    def mutate(root,info,**values):return execute(phone_demo.confirm,info.context,**values)


class PhoneDemoMutation(graphene.ObjectType):
    request_my_demo_phone_verification=RequestDemoPhoneVerification.Field()
    verify_my_demo_phone_code=VerifyDemoPhoneCode.Field()
