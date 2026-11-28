# SPDX-License-Identifier: AGPL-3.0-only
"""Public effective package comparison and permission-separated operator editing."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import services


class GradingPackage(graphene.ObjectType):
    code = graphene.String(required=True)
    organization = graphene.String(required=True)
    name = graphene.String(required=True)
    description = graphene.String(required=True)
    currency = graphene.String(required=True)
    fee_per_card = graphene.Decimal(required=True)
    handling_fee = graphene.Decimal(required=True)
    minimum_cards = graphene.Int(required=True)
    maximum_declared_value = graphene.Decimal()
    business_days_min = graphene.Int(required=True)
    business_days_max = graphene.Int(required=True)
    timeline_note = graphene.String(required=True)
    delay_notice = graphene.String(required=True)
    included_fees = graphene.String(required=True)
    excluded_fees = graphene.String(required=True)
    source_note = graphene.String(required=True)
    valid_from = graphene.DateTime(required=True)
    valid_until = graphene.DateTime(required=True)
    published = graphene.Boolean(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)


class GradingPackageInput(graphene.InputObjectType):
    organization = graphene.String(required=True)
    name = graphene.String(required=True)
    description = graphene.String(default_value='')
    currency = graphene.String(required=True)
    fee_per_card = graphene.Decimal(required=True)
    handling_fee = graphene.Decimal(required=True)
    minimum_cards = graphene.Int(default_value=1)
    maximum_declared_value = graphene.Decimal()
    business_days_min = graphene.Int(required=True)
    business_days_max = graphene.Int(required=True)
    timeline_note = graphene.String(required=True)
    delay_notice = graphene.String(default_value='')
    included_fees = graphene.String(required=True)
    excluded_fees = graphene.String(required=True)
    source_note = graphene.String(required=True)
    valid_from = graphene.DateTime(required=True)
    valid_until = graphene.DateTime(required=True)
    published = graphene.Boolean(default_value=False)


class GradingPackagePage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(GradingPackage), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class GradingFeeTotal(graphene.ObjectType):
    amount = graphene.Decimal(required=True)
    currency = graphene.String(required=True)


class GradingComparisonItem(graphene.ObjectType):
    package = graphene.Field(GradingPackage, required=True)
    eligible = graphene.Boolean(required=True)
    eligibility_issues = graphene.List(graphene.NonNull(graphene.String), required=True)
    listed_fee_total = graphene.Field(GradingFeeTotal)


class GradingComparison(graphene.ObjectType):
    cards = graphene.Int(required=True)
    currency = graphene.String(required=True)
    compared_at = graphene.DateTime(required=True)
    items = graphene.List(graphene.NonNull(GradingComparisonItem), required=True)


class GradingPackageRevision(graphene.ObjectType):
    id = graphene.ID(required=True)
    actor_id = graphene.ID(required=True)
    revision = graphene.Int(required=True)
    snapshot = GenericScalar(required=True)
    created_at = graphene.DateTime(required=True)


class GradingPackageHistoryPage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(GradingPackageRevision), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class GradingGuideQuery(graphene.ObjectType):
    grading_packages = graphene.Field(GradingPackagePage, organization=graphene.String(), currency=graphene.String(), first=graphene.Int(), before_id=graphene.ID(), required=True)
    grading_package = graphene.Field(GradingPackage, code=graphene.String(required=True), required=True)
    compare_grading_packages = graphene.Field(GradingComparison, codes=graphene.List(graphene.NonNull(graphene.String), required=True), cards=graphene.Int(required=True), declared_value_per_card=graphene.Decimal(), required=True)
    admin_grading_packages = graphene.Field(GradingPackagePage, first=graphene.Int(), before_id=graphene.ID(), required=True)
    grading_package_history = graphene.Field(GradingPackageHistoryPage, code=graphene.String(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_grading_packages(root, info, currency=None, **values):
        return services.packages(unit=currency, **values)

    @staticmethod
    def resolve_grading_package(root, info, code):
        return services.detail(code)

    @staticmethod
    def resolve_compare_grading_packages(root, info, codes, **values):
        return services.compare(codes, **values)

    @staticmethod
    def resolve_admin_grading_packages(root, info, **values):
        return services.admin_packages(info.context, **values)

    @staticmethod
    def resolve_grading_package_history(root, info, code, **values):
        return services.history(info.context, code, **values)


class SaveGradingPackage(graphene.Mutation):
    class Arguments:
        code = graphene.String(required=True)
        expected_revision = graphene.Int(required=True)
        input = GradingPackageInput(required=True)
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    package = graphene.Field(GradingPackage)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)

    @staticmethod
    def mutate(root, info, code, expected_revision, input):
        try:
            # Omitted nullable cap has the same explicit meaning as null: no cap.
            values = {**dict(input), 'maximum_declared_value': input.get('maximum_declared_value')}
            row, changed = services.save(info.context, code, expected_revision, values)
            return SaveGradingPackage(ok=True, changed=changed, package=row, errors=[])
        except DomainError as error:
            return SaveGradingPackage(ok=False, changed=False, package=None, errors=[error.as_dict()])


class GradingGuideMutation(graphene.ObjectType):
    save_grading_package = SaveGradingPackage.Field()
