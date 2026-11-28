# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit private projections for reporters and permission-bound reviewers."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError, ErrorCode
from . import services
from .models import ViolationReport, ReportDecision


class ViolationReportType(graphene.ObjectType):
    """Only the reporter and reviewers may read this payload; never public content."""
    id = graphene.ID(required=True)
    source_context = GenericScalar(required=True)
    private_expires_at = graphene.DateTime()
    target_kind = graphene.String(required=True)
    target_reference = graphene.ID(required=True)
    reason = graphene.String(required=True)
    details = graphene.String(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    decision_reason = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)


class AdminViolationReportType(ViolationReportType):
    source_actor_id = graphene.ID()
    reporter_id = graphene.ID(required=True)
    subject_id = graphene.ID()


class MyViolationReportPage(graphene.ObjectType):
    reports = graphene.List(graphene.NonNull(ViolationReportType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AdminViolationReportPage(graphene.ObjectType):
    reports = graphene.List(graphene.NonNull(AdminViolationReportType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class ReportDecisionType(graphene.ObjectType):
    id = graphene.ID(required=True)
    actor_id = graphene.ID(required=True)
    previous_status = graphene.String(required=True)
    status = graphene.String(required=True)
    reason = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)


class ReportDecisionPage(graphene.ObjectType):
    events = graphene.List(graphene.NonNull(ReportDecisionType), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


def report_page(rows, first=None, before_id=None):
    batch, more = services.page(rows, first, before_id)
    return dict(reports=batch, has_next_page=more, end_id=batch[-1].pk if batch else None)


class ReportQuery(graphene.ObjectType):
    my_violation_reports = graphene.Field(MyViolationReportPage, first=graphene.Int(), before_id=graphene.ID(), required=True)
    my_violation_report = graphene.Field(ViolationReportType, id=graphene.ID(required=True), required=True)
    admin_violation_reports = graphene.Field(AdminViolationReportPage, first=graphene.Int(), before_id=graphene.ID(),
                                            status=graphene.String(), target_kind=graphene.String(), required=True)
    admin_violation_report = graphene.Field(AdminViolationReportType, id=graphene.ID(required=True), required=True)
    violation_report_history = graphene.Field(ReportDecisionPage, report_id=graphene.ID(required=True),
                                             first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_my_violation_reports(root, info, **values):
        user = services.current_actor(info.context)
        return report_page(services.retained().filter(reporter=user), **values)

    @staticmethod
    def resolve_my_violation_report(root, info, id):
        user = services.current_actor(info.context)
        row = services.retained().filter(reporter=user, pk=services.identity(id)).first()
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'id')
        return row

    @staticmethod
    def resolve_admin_violation_reports(root, info, status=None, target_kind=None, **values):
        user=services.reviewer(info.context)
        rows = services.review_scope(user)
        if status is not None:
            if status not in ViolationReport.Status.values:
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'status')
            rows = rows.filter(status=status)
        if target_kind is not None:
            private_permission = services.PRIVATE_REVIEW_PERMISSIONS.get(target_kind)
            if private_permission and not user.has_perm(private_permission):
                raise DomainError(ErrorCode.AUTH_FORBIDDEN)
            if target_kind not in services.REASONS:
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'targetKind')
            rows = rows.filter(target_kind=target_kind)
        return report_page(rows, **values)

    @staticmethod
    def resolve_admin_violation_report(root, info, id):
        user=services.reviewer(info.context)
        row = services.review_scope(user).filter(pk=services.identity(id)).first()
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'id')
        return row

    @staticmethod
    def resolve_violation_report_history(root, info, report_id, first=None, before_id=None):
        user=services.reviewer(info.context)
        report_id = services.identity(report_id, 'reportId')
        if not services.review_scope(user).filter(pk=report_id).exists():
            raise DomainError(ErrorCode.NOT_FOUND, 'reportId')
        batch, more = services.page(ReportDecision.objects.filter(report_id=report_id), first, before_id)
        return dict(events=batch, has_next_page=more, end_id=batch[-1].pk if batch else None)


class ViolationReportResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    report = graphene.Field(ViolationReportType)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def result(operation, **values):
    try:
        row, changed = operation(**values)
        return ViolationReportResult(ok=True, changed=changed, report=row, errors=[])
    except DomainError as error:
        return ViolationReportResult(ok=False, changed=False, errors=[error.as_dict()])


class SubmitViolationReport(graphene.Mutation):
    class Arguments:
        target_kind = graphene.String(required=True)
        target_reference = graphene.ID(required=True)
        reason = graphene.String(required=True)
        details = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = ViolationReportResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.submit, info=info, **values)


class ReviewViolationReport(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
        status = graphene.String(required=True)
        reason = graphene.String(required=True)
    Output = ViolationReportResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.decide, request=info.context, **values)


class ReportCommentAuthor(graphene.Mutation):
    class Arguments:
        comment_id=graphene.ID(required=True)
        reason=graphene.String(required=True)
        details=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
    Output=ViolationReportResult
    @staticmethod
    def mutate(root,info,**values):return result(services.report_comment_author,info=info,**values)


class ReportStoreOwner(graphene.Mutation):
    class Arguments:
        store_id=graphene.ID(required=True)
        reason=graphene.String(required=True)
        details=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
    Output=ViolationReportResult
    @staticmethod
    def mutate(root,info,**values):return result(services.report_store_owner,info=info,**values)


class ReportGradingCertificate(graphene.Mutation):
    class Arguments:
        result_id=graphene.ID(required=True)
        card_reference=graphene.String(required=True)
        share_certificate_details=graphene.Boolean(required=True)
        reason=graphene.String(required=True)
        details=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
    Output=ViolationReportResult
    @staticmethod
    def mutate(root,info,**values):return result(services.report_certificate,info=info,**values)


class ReportBuyingRequest(graphene.Mutation):
    """Report an open, visible buying post; no arbitrary author ID input."""
    class Arguments:
        request_id = graphene.ID(required=True)
        reason = graphene.String(required=True)
        details = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = ViolationReportResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.report_buying_request, info=info, **values)


class ReportSellerProposal(graphene.Mutation):
    """The buying post owner explicitly shares one received private proposal."""
    class Arguments:
        proposal_id = graphene.ID(required=True)
        share_proposal_details = graphene.Boolean(required=True)
        reason = graphene.String(required=True)
        details = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = ViolationReportResult

    @staticmethod
    def mutate(root, info, **values):
        return result(services.report_seller_proposal, info=info, **values)


class ReportMutation(graphene.ObjectType):
    report_buying_request = ReportBuyingRequest.Field()
    report_received_seller_proposal = ReportSellerProposal.Field()
    report_comment_author=ReportCommentAuthor.Field()
    report_store_owner=ReportStoreOwner.Field()
    report_my_grading_certificate=ReportGradingCertificate.Field()
    submit_violation_report = SubmitViolationReport.Field()
    review_violation_report = ReviewViolationReport.Field()
