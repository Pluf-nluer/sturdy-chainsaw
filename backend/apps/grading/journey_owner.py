# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit, allowlisted fuzcake owner actions with real-admin audit attribution.

The adapter validates arguments against each existing local GraphQL field and
executes only that fixed field. It cannot forward arbitrary GraphQL, choose an
upstream token or replace request.user. Consent/fee/address acknowledgments are
still required by the original workflow.
"""
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone
from graphql import parse, validate, execute_sync

from apps.accounts.models import User
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.warehouse.models import Holding
from . import access, journey as j, batches
from .models import (Submission, GradingReturnRequest, GradingListingRequest, GradingCase,
                     GradeSubmitJourney as Journey, GradeSubmitCommand as Command, GradeSubmitEvent as Event)

# Field -> target argument and the resource that must belong to the selected submission.
OPERATIONS = {
    'cancelMyGradingSubmission': ('id',Submission),
    'decideMyGradingReceipt': ('id',Submission),
    'decideMyGradingResult': ('submissionId',Submission),
    'requestMyGradingReturn': ('submissionId',Submission),
    'cancelMyGradingReturn': ('id',GradingReturnRequest),
    'confirmMyGradingReturn': ('id',GradingReturnRequest),
    'requestMyStorageHolding': ('submissionId',Submission),
    'changeMyStorageHolding': ('id',Holding),
    'requestMyStorageExtension': ('id',Holding),
    'withdrawMyStorageExtension': ('id',Holding),
    'requestMyGradingListing': ('submissionId',Submission),
    'withdrawMyGradingListingRequest': ('id',GradingListingRequest),
    'openMyGradingCase': ('submissionId',Submission),
    'openGradingShipmentCase': ('submissionId',Submission),
    'withdrawMyGradingCase': ('id',GradingCase),
    'addMyGradingCaseMessage': ('id',GradingCase),
}


def target(request, submission_id, lock=False):
    user=j.actor(request,True,True)
    row=Submission.objects.filter(pk=identifier(submission_id,'submissionId')).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'submissionId')
    if lock:
        list(User.objects.select_for_update().filter(pk__in={user.pk,row.owner_id}).order_by('pk'))
        user=j.actor(request,True,True)
    if not access.fuzcake_operator(user,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user,row


def serializable(value):
    return json.loads(json.dumps(value,cls=DjangoJSONEncoder))


def offer(request, submission_id, kind):
    user,row=target(request,submission_id)
    with access.delegated(user,row):
        if kind=='STORAGE':
            from apps.warehouse.services import offer as operation
        elif kind=='LISTING':
            from .listings import offer as operation
        else:raise DomainError(ErrorCode.VALIDATION_INVALID,'kind')
        result=operation(request,row.pk)
    fresh=j.actor(request,True,True)
    if not access.fuzcake_operator(fresh,row.owner_id):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return serializable(result)


def operation_document(operation, arguments, nonce, submission):
    """Use canonical argument types/defaults; reject unknown fields before local execution."""
    from apps.core.schema import schema
    if operation not in OPERATIONS or not isinstance(arguments,dict):raise DomainError(ErrorCode.VALIDATION_INVALID,'operation')
    try:
        if len(json.dumps(arguments).encode())>65536:raise ValueError
    except (ValueError,TypeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'arguments') from None
    field=schema.graphql_schema.mutation_type.fields.get(operation)
    if field is None:raise DomainError(ErrorCode.INTERNAL_ERROR)
    values=dict(arguments)
    if set(values)-set(field.args):raise DomainError(ErrorCode.PARAMETER_UNKNOWN,'arguments')
    if 'clientReference' in field.args:
        if 'clientReference' in values and str(values['clientReference'])!=str(nonce):raise DomainError(ErrorCode.CONFLICT,'clientReference')
        values['clientReference']=str(nonce)
    anchor,model=OPERATIONS[operation]
    value=values.get(anchor)
    if model is Submission:
        if identifier(value,anchor)!=submission.pk:raise DomainError(ErrorCode.NOT_FOUND,anchor)
    else:
        id=batches.reference(value) if model is GradingListingRequest else identifier(value,anchor)
        source=model.objects.filter(pk=id,submission=submission,owner_id=submission.owner_id).first()
        if source is None:raise DomainError(ErrorCode.NOT_FOUND,anchor)
        if model is GradingReturnRequest and source.mode!='MANUAL':raise DomainError(ErrorCode.GRADING_RESULT_MODE)
    definitions=','.join('$'+key+':'+str(field.args[key].type) for key in values)
    bindings=','.join(key+':$'+key for key in values)
    document=parse('mutation GradeSubmitOwner('+definitions+'){action:'+operation+'('+bindings+'){ok changed errors{code field message params}}}')
    if validate(schema.graphql_schema,document):raise DomainError(ErrorCode.VALIDATION_INVALID,'arguments')
    return schema.graphql_schema,document,values


@transaction.atomic
def execute(request, submission_id, operation, arguments, client_reference, operations_confirmed):
    """Run one canonical owner action and its delegation audit in the same transaction."""
    user,row=target(request,submission_id,True)
    if operations_confirmed is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED)
    nonce=batches.reference(client_reference)
    graph,document,values=operation_document(operation,arguments,nonce,row)
    hashed=j.fingerprint([row.pk,operation,serializable(values)])
    old=Command.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.digest!=hashed or old.capacity!='DELEGATED_OWNER':raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return dict(command_id=old.pk,recorded=False,affected=old.affected)
    existing_journey=Journey.objects.filter(submission=row).first()
    full=bool(existing_journey and existing_journey.events.count()>=j.config()['max_events'])
    terminal=operation.startswith(('cancel','confirm','withdraw')) or operation=='changeMyStorageHolding'
    if full and not terminal:raise DomainError(ErrorCode.GRADING_JOURNEY_LIMIT)
    with access.delegated(user,row):
        outcome=execute_sync(graph,document,context_value=request,variable_values=values)
    if outcome.errors:raise DomainError(ErrorCode.VALIDATION_INVALID,'arguments')
    result=outcome.data['action']
    if not result['ok']:
        error=result['errors'][0]
        raise DomainError(ErrorCode(error['code']),error.get('field'),error.get('message'),error.get('params'))
    if full and not result['changed']:raise DomainError(ErrorCode.GRADING_JOURNEY_LIMIT)
    row=Submission.objects.select_for_update().get(pk=row.pk)
    journey,new=Journey.objects.select_for_update().get_or_create(submission=row,
        defaults=dict(cards={card['reference']:'NOT_RECORDED' for card in row.cards}))
    before=dict(cards=dict(journey.cards),checks=dict(journey.checks))
    if not new:journey.revision+=1
    journey.save(update_fields=['revision','updated_at'])
    command=Command.objects.create(actor=user,client_reference=nonce,digest=hashed,operation=operation,
        capacity='DELEGATED_OWNER',scope_kind='SUBMISSION',scope_id=row.pk,affected=[row.pk])
    event=Event.objects.create(journey=journey,command=command,revision=journey.revision,kind='OWNER_ACTION',
        milestone='OWNER_ACTION',card_references=list(journey.cards),before=before,after=before,
        source=dict(operation=operation,sourceChanged=result['changed']),occurred_at=timezone.now(),
        public_message='An authorized fuzcake administrator recorded an owner action: '+operation+'.',
        evidence_reference=None,private_expires_at=j.private_expiry())
    from apps.notifications.grading_events import recorded
    recorded(event,row)
    return dict(command_id=command.pk,recorded=True,affected=[row.pk])


@transaction.atomic
def submit(request, owner_id, client_reference, operations_confirmed, **values):
    """Create a Persona intake through the canonical service with explicit admin consent."""
    from . import submissions
    user=j.actor(request,True,True)
    owner_id=identifier(owner_id,'ownerId')
    list(User.objects.select_for_update().filter(pk__in={user.pk,owner_id}).order_by('pk'))
    user=j.actor(request,True,True)
    target_owner=User.objects.filter(pk=owner_id,is_active=True).first()
    if target_owner is None or not access.fuzcake_operator(user,owner_id):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if operations_confirmed is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED)
    nonce=batches.reference(client_reference)
    hashed=j.fingerprint(['submitMyGradingSubmission',owner_id,serializable(values)])
    old=Command.objects.filter(actor=user,client_reference=nonce).first()
    if old:
        if old.digest!=hashed or old.capacity!='DELEGATED_OWNER':raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return dict(command_id=old.pk,recorded=False,affected=old.affected)
    with access.delegated_creation(user,target_owner):
        result,changed=submissions.submit(request,client_reference=nonce,**values)
    if not changed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
    row=Submission.objects.get(pk=result['id'])
    journey=Journey.objects.create(submission=row,cards={card['reference']:'NOT_RECORDED' for card in row.cards})
    command=Command.objects.create(actor=user,client_reference=nonce,digest=hashed,operation='submitMyGradingSubmission',
        capacity='DELEGATED_OWNER',scope_kind='SUBMISSION',scope_id=row.pk,affected=[row.pk])
    event=Event.objects.create(journey=journey,command=command,revision=journey.revision,kind='OWNER_ACTION',
        milestone='OWNER_ACTION',card_references=list(journey.cards),before={},
        after=dict(cards=journey.cards,checks={}),source=dict(operation='submitMyGradingSubmission',sourceChanged=True),
        occurred_at=timezone.now(),public_message='An authorized fuzcake administrator created the intake request.',
        evidence_reference=None,private_expires_at=j.private_expiry())
    from apps.notifications.grading_events import recorded
    recorded(event,row)
    return dict(command_id=command.pk,recorded=True,affected=[row.pk])
