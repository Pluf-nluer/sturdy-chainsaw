# SPDX-License-Identifier: AGPL-3.0-only
"""Private warehouse evidence and owner confirmation GraphQL operations."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import receipts, receipt_images


class IntakeImage(graphene.ObjectType):
    id=graphene.ID(required=True)
    kind=graphene.String(required=True)
    card_reference=graphene.String(required=True)
    url=graphene.String(required=True)
    size=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class IntakeReceipt(graphene.ObjectType):
    id=graphene.ID(required=True)
    submission_id=graphene.ID(required=True)
    payload=GenericScalar(required=True)
    observed_issues=graphene.List(graphene.NonNull(graphene.String),required=True)
    unresolved_issues=graphene.List(graphene.NonNull(graphene.String),required=True)
    images=graphene.List(graphene.NonNull(IntakeImage),required=True)
    recorded_revision=graphene.Int(required=True)
    submission_revision=graphene.Int(required=True)
    submission_status=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class IntakeReceiptPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(IntakeReceipt),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class ReceivedCardInput(graphene.InputObjectType):
    reference=graphene.String(required=True)
    declared_reference=graphene.String()
    name=graphene.String(required=True)
    set_name=graphene.String(default_value='')
    number=graphene.String(default_value='')
    language=graphene.String(default_value='')
    notes=graphene.String(default_value='')
    condition=graphene.String(required=True)
    identity_matches=graphene.Boolean(required=True)
    front_image_id=graphene.ID(required=True)
    back_image_id=graphene.ID(required=True)


class IntakeReceiptInput(graphene.InputObjectType):
    handover_method=graphene.String(required=True)
    received_at=graphene.DateTime(required=True)
    package_condition=graphene.String(required=True)
    label_note=graphene.String(default_value='')
    packing_list_present=graphene.Boolean(required=True)
    document_notes=graphene.String(default_value='')
    package_image_id=graphene.ID(required=True)
    label_image_id=graphene.ID()
    packing_list_image_id=graphene.ID()
    cards=graphene.List(graphene.NonNull(ReceivedCardInput),required=True)
    resolved_issues=graphene.List(graphene.NonNull(graphene.String),default_value=[])
    resolution_note=graphene.String(default_value='')


class ReceiptQuery(graphene.ObjectType):
    my_grading_receipt=graphene.Field(IntakeReceipt,id=graphene.ID(required=True))
    admin_grading_receipt=graphene.Field(IntakeReceipt,id=graphene.ID(required=True))
    my_grading_receipt_history=graphene.Field(IntakeReceiptPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_grading_receipt_history=graphene.Field(IntakeReceiptPage,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)

    @staticmethod
    def resolve_my_grading_receipt(root,info,**values):return receipts.latest(info.context,**values)
    @staticmethod
    def resolve_admin_grading_receipt(root,info,**values):return receipts.latest(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_grading_receipt_history(root,info,**values):return receipts.history(info.context,**values)
    @staticmethod
    def resolve_admin_grading_receipt_history(root,info,**values):return receipts.history(info.context,staff=True,**values)


class ReceiptResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    receipt=graphene.Field(IntakeReceipt)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def result(operation,request,**values):
    try:
        row,changed=operation(request,**values)
        return ReceiptResult(ok=True,changed=changed,receipt=row,errors=[])
    except DomainError as error:return ReceiptResult(ok=False,changed=False,receipt=None,errors=[error.as_dict()])


class UploadGradingIntakeImage(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        kind=graphene.String(required=True)
        image_base64=graphene.String(required=True)
        card_reference=graphene.String(default_value='')
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    image=graphene.Field(IntakeImage)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)

    @staticmethod
    def mutate(root,info,**values):
        try:
            row,changed=receipt_images.upload(info.context,**values)
            return UploadGradingIntakeImage(ok=True,changed=changed,image=row,errors=[])
        except DomainError as error:return UploadGradingIntakeImage(ok=False,changed=False,image=None,errors=[error.as_dict()])


class RecordGradingReceipt(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        input=IntakeReceiptInput(required=True)
    Output=ReceiptResult

    @staticmethod
    def mutate(root,info,input,**values):
        data=dict(input)
        data.setdefault('label_image_id',None);data.setdefault('packing_list_image_id',None)
        data['cards']=[{**dict(card),'declared_reference':card.get('declared_reference')} for card in input.cards]
        return result(receipts.record,info.context,values=data,**values)


class DecideMyGradingReceipt(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        receipt_id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        message=graphene.String(default_value='')
    Output=ReceiptResult

    @staticmethod
    def mutate(root,info,**values):return result(receipts.decide,info.context,**values)


class ReceiptMutation(graphene.ObjectType):
    upload_grading_intake_image=UploadGradingIntakeImage.Field()
    record_grading_receipt=RecordGradingReceipt.Field()
    decide_my_grading_receipt=DecideMyGradingReceipt.Field()
