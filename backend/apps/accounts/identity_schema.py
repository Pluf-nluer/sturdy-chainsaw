# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit private manual identity review contract."""
import graphene
from apps.core.errors import DomainError
from .schema import IssueType
from . import identity_review as service


class IdentityEvidenceImage(graphene.ObjectType):
    id = graphene.ID(required=True)
    evidence_reference = graphene.UUID(required=True)
    kind = graphene.String(required=True)
    size = graphene.Int(required=True)
    created_revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    url = graphene.String(required=True)


class IdentityEvent(graphene.ObjectType):
    revision = graphene.Int(required=True)
    action = graphene.String(required=True)
    status = graphene.String(required=True)
    legal_name = graphene.String(required=True)
    country = graphene.String(required=True)
    evidence_reference = graphene.UUID(required=True)
    message = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)
    actor_id = graphene.ID()
    evidence_images = graphene.List(graphene.NonNull(IdentityEvidenceImage), required=True)


class IdentitySubmission(graphene.ObjectType):
    id = graphene.UUID(required=True)
    owner_id = graphene.ID()
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    expires_at = graphene.DateTime(required=True)
    source = graphene.String(required=True)
    official_identity_verified = graphene.Boolean(required=True)
    legal_name = graphene.String()
    country = graphene.String()
    evidence_reference = graphene.UUID()
    events = graphene.List(graphene.NonNull(IdentityEvent))
    evidence_images = graphene.List(graphene.NonNull(IdentityEvidenceImage))


class IdentityPage(graphene.ObjectType):
    submissions = graphene.List(graphene.NonNull(IdentitySubmission), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.UUID()


class IdentityQuery(graphene.ObjectType):
    my_identity_submissions = graphene.Field(IdentityPage, before_id=graphene.UUID(), status=graphene.String(), required=True)
    my_identity_submission = graphene.Field(IdentitySubmission, id=graphene.UUID(required=True), required=True)
    admin_identity_submissions = graphene.Field(IdentityPage, before_id=graphene.UUID(), status=graphene.String(), required=True)
    admin_identity_submission = graphene.Field(IdentitySubmission, id=graphene.UUID(required=True), required=True)

    @staticmethod
    def resolve_my_identity_submissions(root, info, **values):
        return service.listing(info.context, **values)

    @staticmethod
    def resolve_my_identity_submission(root, info, **values):
        return service.readable(info.context, **values)

    @staticmethod
    def resolve_admin_identity_submissions(root, info, **values):
        return service.listing(info.context, admin=True, **values)

    @staticmethod
    def resolve_admin_identity_submission(root, info, **values):
        return service.readable(info.context, admin=True, **values)


class IdentityOperation(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    submission = graphene.Field(IdentitySubmission)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def execute(fn, request, **values):
    try:
        submission, changed = fn(request, **values)
        return IdentityOperation(ok=True, changed=changed, submission=submission, errors=[])
    except DomainError as error:
        return IdentityOperation(ok=False, changed=False, errors=[error.as_dict()])


class SubmitIdentity(graphene.Mutation):
    class Arguments:
        client_reference = graphene.UUID(required=True)
        legal_name = graphene.String(required=True)
        country = graphene.String(required=True)
        evidence_reference = graphene.UUID(required=True)
        consent = graphene.Boolean(required=True)
    Output = IdentityOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(service.submit, info.context, **values)


class ReviewIdentity(graphene.Mutation):
    class Arguments:
        id = graphene.UUID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        evidence_checked = graphene.Boolean(required=True)
        decision = graphene.String(required=True)
        message = graphene.String(required=True)
    Output = IdentityOperation

    @staticmethod
    def mutate(root, info, decision, message, **values):
        # Keep owner-only actions out of the reviewer command even for superusers.
        if decision not in ('APPROVED', 'REJECTED', 'NEEDS_INFO'):
            from apps.core.errors import ErrorCode
            return IdentityOperation(ok=False, changed=False, errors=[DomainError(ErrorCode.VALIDATION_INVALID, 'decision').as_dict()])
        return execute(service.transition, info.context, action=decision, text=message, **values)


class ResubmitIdentity(graphene.Mutation):
    class Arguments:
        id = graphene.UUID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        legal_name = graphene.String(required=True)
        country = graphene.String(required=True)
        evidence_reference = graphene.UUID(required=True)
    Output = IdentityOperation

    @staticmethod
    def mutate(root, info, legal_name, country, evidence_reference, **values):
        return execute(service.transition, info.context, action='RESUBMITTED',
                       fields=dict(legal_name=legal_name, country=country, evidence_reference=evidence_reference), **values)


class WithdrawIdentity(graphene.Mutation):
    class Arguments:
        id = graphene.UUID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
    Output = IdentityOperation

    @staticmethod
    def mutate(root, info, **values):
        return execute(service.transition, info.context, action='WITHDRAWN', **values)


class UploadIdentityEvidence(graphene.Mutation):
    class Arguments:
        id = graphene.UUID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        kind = graphene.String(required=True)
        image_base64 = graphene.String(required=True)
        consent = graphene.Boolean(required=True)
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    image = graphene.Field(IdentityEvidenceImage)
    submission_revision = graphene.Int()
    errors = graphene.List(graphene.NonNull(IssueType), required=True)

    @staticmethod
    def mutate(root, info, **values):
        from . import identity_images
        try:
            image, revision, changed = identity_images.upload(info.context, **values)
            return UploadIdentityEvidence(ok=True, changed=changed, image=image, submission_revision=revision, errors=[])
        except DomainError as error:
            return UploadIdentityEvidence(ok=False, changed=False, errors=[error.as_dict()])


class IdentityMutation(graphene.ObjectType):
    upload_my_identity_evidence = UploadIdentityEvidence.Field()
    submit_my_identity = SubmitIdentity.Field()
    resubmit_my_identity = ResubmitIdentity.Field()
    withdraw_my_identity = WithdrawIdentity.Field()
    review_identity_submission = ReviewIdentity.Field()
