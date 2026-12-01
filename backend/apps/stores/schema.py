# SPDX-License-Identifier: AGPL-3.0-only
"""Submit, inspect and review seller applications with explicit access boundaries."""
import graphene
from graphene_django import DjangoObjectType
from apps.accounts.schema import Result, execute
from apps.core.errors import DomainError, ErrorCode
from .models import SellerApplication
from . import onboarding
from .onboarding_schema import SellerApplicationVersionQuery, SellerApplicationVersionMutation, SellerApplicationVersionResult, result as version_result


class SellerApplicationType(DjangoObjectType):
    """Private onboarding details visible to the owner or authorized reviewer."""

    applicant_id = graphene.ID(required=True)
    applicant_username = graphene.String(required=True)
    applicant_email = graphene.String(required=True)
    applicant_display_name = graphene.String(required=True)

    @staticmethod
    def resolve_applicant_id(root, info):
        return root.user_id

    @staticmethod
    def resolve_applicant_username(root, info):
        return root.user.username

    @staticmethod
    def resolve_applicant_email(root, info):
        return root.user.email

    @staticmethod
    def resolve_applicant_display_name(root, info):
        return root.user.display_name or root.user.username

    class Meta:
        model = SellerApplication
        fields = ('id', 'store_name', 'legal_name', 'business_registration', 'country',
                  'description', 'evidence_reference', 'status', 'decision_reason',
                  'reviewed_at', 'submitted_at', 'updated_at', 'revision', 'submission_version')


class SellerInput(graphene.InputObjectType):
    """Required store and legal names; supporting identity evidence is optional."""

    store_name = graphene.String(required=True)
    legal_name = graphene.String(required=True)
    business_registration = graphene.String()
    country = graphene.String()
    description = graphene.String()
    evidence_reference = graphene.String()


def submit(request, values):
    """Legacy submit: serialized and audited, without a client revision or nonce contract."""
    onboarding.submit(request, values)
    return True


def review(request, application_id, decision, reason=''):
    """Legacy review applies to the current locked version; new clients should use the version-bound mutation."""
    onboarding.review(request, application_id, decision, reason)
    return True


class SubmitSellerApplication(graphene.Mutation):
    """Send an application for human identity review."""

    class Arguments:
        input = SellerInput(required=True)

    Output = Result

    @staticmethod
    def mutate(root, info, input):
        """Validate and persist the caller's application."""
        return execute(submit, request=info.context, values=dict(input))


class ReviewSellerApplication(graphene.Mutation):
    """Approve, reject or request additional evidence; self-review is forbidden."""

    class Arguments:
        id = graphene.Int(required=True)
        decision = graphene.String(required=True)
        reason = graphene.String(default_value='')

    Output = Result

    @staticmethod
    def mutate(root, info, id, decision, reason):
        """Apply a decision only to a pending application."""
        return execute(review, request=info.context, application_id=id, decision=decision, reason=reason)


class SellerQuery(SellerApplicationVersionQuery):
    """Owner tracking and permission-protected reviewer inbox."""
    seller_application_for_review = graphene.Field(SellerApplicationType, id=graphene.ID(required=True), required=True)

    @staticmethod
    def resolve_seller_application_for_review(root, info, id):
        return onboarding.detail(info.context, id)

    my_seller_application = graphene.Field(SellerApplicationType)
    seller_applications = graphene.List(graphene.NonNull(SellerApplicationType), first=graphene.Int(), required=True)

    @staticmethod
    def resolve_my_seller_application(root, info):
        """Return the owner's application and latest decision reason."""
        return SellerApplication.objects.filter(user=onboarding.current(info.context)).first()

    @staticmethod
    def resolve_seller_applications(root, info, first=None):
        """Return pending submissions to authorized reviewers with bounded pagination."""
        from django.conf import settings
        user = onboarding.current(info.context, True)
        if not user.has_perm('stores.review_sellerapplication'):
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        first = settings.POLICY['catalog']['default_page_size'] if first is None else first
        if not 1 <= first <= settings.POLICY['catalog']['max_page_size']:
            raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
        return SellerApplication.objects.filter(status='PENDING').order_by('submitted_at', 'id')[:first]


class SubmitSellerApplicationVersion(graphene.Mutation):
    class Arguments:
        input = SellerInput(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
    Output = SellerApplicationVersionResult

    @staticmethod
    def mutate(root, info, input, **values):
        return version_result(onboarding.submit, info.context, values=dict(input), **values)


class SellerMutation(SellerApplicationVersionMutation):
    """Seller onboarding commands."""
    submit_seller_application_version = SubmitSellerApplicationVersion.Field()

    submit_seller_application = SubmitSellerApplication.Field()
    review_seller_application = ReviewSellerApplication.Field()
