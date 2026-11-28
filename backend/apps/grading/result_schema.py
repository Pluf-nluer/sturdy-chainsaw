# SPDX-License-Identifier: AGPL-3.0-only
"""Versioned private manual and demo result contracts and explicit owner follow-up intentions."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import results


class ResultCardInput(graphene.InputObjectType):
    reference=graphene.String(required=True)
    outcome=graphene.String(required=True)
    identity_matches=graphene.Boolean(required=True)
    grade=graphene.String(default_value='')
    certificate_number=graphene.String(default_value='')
    reason=graphene.String(default_value='')
    notes=graphene.String(default_value='')


class GradingResultInput(graphene.InputObjectType):
    received_at=graphene.DateTime(required=True)
    cards=graphene.List(graphene.NonNull(ResultCardInput),required=True)
    carrier=graphene.String(default_value='')
    tracking_number=graphene.String(default_value='')
    public_message=graphene.String(default_value='')


class ResultCard(graphene.ObjectType):
    reference=graphene.String(required=True)
    name=graphene.String(required=True)
    outcome=graphene.String(required=True)
    grade=graphene.String(required=True)
    certificate_number=graphene.String(required=True)
    identity_matches=graphene.Boolean(required=True)
    reason=graphene.String(required=True)
    notes=graphene.String(required=True)
    received=graphene.Boolean(required=True)
    certificate_verified=graphene.Boolean(required=True)


class ResultIssue(graphene.ObjectType):
    reference=graphene.String(required=True)
    code=graphene.String(required=True)


class ResultDecision(graphene.ObjectType):
    id=graphene.ID(required=True)
    result_id=graphene.ID(required=True)
    submission_id=graphene.ID(required=True)
    decision=graphene.String(required=True)
    requested_action=graphene.String()
    action_executed=graphene.Boolean(required=True)
    is_demo=graphene.Boolean(required=True)
    message=graphene.String(required=True)
    submission_revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class GradingResult(graphene.ObjectType):
    id=graphene.ID(required=True)
    submission_id=graphene.ID(required=True)
    batch_id=graphene.ID(required=True)
    version=graphene.Int(required=True)
    recorded_submission_revision=graphene.Int(required=True)
    submission_revision=graphene.Int(required=True)
    submission_status=graphene.String(required=True)
    is_latest=graphene.Boolean(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    certificate_verified=graphene.Boolean(required=True)
    records_checked=graphene.Boolean(required=True)
    organization=graphene.String(required=True)
    received_at=graphene.DateTime(required=True)
    carrier=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    public_message=graphene.String(required=True)
    cards=graphene.List(graphene.NonNull(ResultCard),required=True)
    unresolved_issues=graphene.List(graphene.NonNull(ResultIssue),required=True)
    created_at=graphene.DateTime(required=True)
    can_confirm=graphene.Boolean(required=True)
    owner_decision=graphene.Field(ResultDecision)


class AdminGradingResult(GradingResult):
    evidence_reference=graphene.UUID()
    internal_note=graphene.String(required=True)
    recorded_by_id=graphene.ID(required=True)


class GradingResultQuery(graphene.ObjectType):
    my_grading_results=graphene.List(graphene.NonNull(GradingResult),submission_id=graphene.ID(required=True),required=True)
    admin_grading_results=graphene.List(graphene.NonNull(AdminGradingResult),submission_id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_my_grading_results(root,info,**values):return results.history(info.context,**values)
    @staticmethod
    def resolve_admin_grading_results(root,info,**values):return results.history(info.context,staff=True,**values)


class RecordGradingResult(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        input=GradingResultInput(required=True)
        demo_accepted=graphene.Boolean(required=True)
        internal_note=graphene.String(default_value='')
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    result=graphene.Field(AdminGradingResult)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            result,changed=results.record(info.context,**values)
            return RecordGradingResult(ok=True,changed=changed,result=result,errors=[])
        except DomainError as error:return RecordGradingResult(ok=False,changed=False,result=None,errors=[error.as_dict()])


class DecideGradingResult(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        result_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
        requested_action=graphene.String(default_value='')
        message=graphene.String(default_value='')
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    decision=graphene.Field(ResultDecision)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            decision,changed=results.decide(info.context,**values)
            return DecideGradingResult(ok=True,changed=changed,decision=decision,errors=[])
        except DomainError as error:return DecideGradingResult(ok=False,changed=False,decision=None,errors=[error.as_dict()])


class RecordManualGradingResult(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        input=GradingResultInput(required=True)
        records_checked=graphene.Boolean(required=True)
        evidence_reference=graphene.UUID(required=True)
        internal_note=graphene.String(default_value='')
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    result=graphene.Field(AdminGradingResult)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            result,changed=results.record_manual(info.context,**values)
            return RecordManualGradingResult(ok=True,changed=changed,result=result,errors=[])
        except DomainError as error:return RecordManualGradingResult(ok=False,changed=False,errors=[error.as_dict()])


class DecideManualGradingResult(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        result_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        result_reviewed=graphene.Boolean(required=True)
        requested_action=graphene.String(default_value='')
        message=graphene.String(default_value='')
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    decision=graphene.Field(ResultDecision)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            decision,changed=results.decide_manual(info.context,**values)
            return DecideManualGradingResult(ok=True,changed=changed,decision=decision,errors=[])
        except DomainError as error:return DecideManualGradingResult(ok=False,changed=False,errors=[error.as_dict()])


class GradingResultMutation(graphene.ObjectType):
    admin_record_grading_result=RecordManualGradingResult.Field()
    decide_my_grading_result=DecideManualGradingResult.Field()
    admin_record_demo_grading_result=RecordGradingResult.Field()
    decide_my_demo_grading_result=DecideGradingResult.Field()
