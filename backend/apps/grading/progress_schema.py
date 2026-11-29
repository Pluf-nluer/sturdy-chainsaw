# SPDX-License-Identifier: AGPL-3.0-only
"""Typed owner-only grading overview; record references never grant write capabilities."""
import graphene
from . import progress
from .journey_schema import GradeSubmitJourney


class GradingProgressRecord(graphene.ObjectType):
    id = graphene.ID(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int()
    version = graphene.Int()
    source = graphene.String(required=True)
    is_demo = graphene.Boolean()
    updated_at = graphene.DateTime()
    requested_action = graphene.String()


class GradingProgressStatusCount(graphene.ObjectType):
    status = graphene.String(required=True)
    count = graphene.Int(required=True)


class GradingProgressComponent(graphene.ObjectType):
    key = graphene.String(required=True)
    availability = graphene.String(required=True)
    coverage = graphene.String(required=True)
    total_count = graphene.Int()
    latest = graphene.Field(GradingProgressRecord)
    status_counts = graphene.List(graphene.NonNull(GradingProgressStatusCount))


class GradingProgress(graphene.ObjectType):
    journey=graphene.Field(GradeSubmitJourney)
    submission_id = graphene.ID(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)
    observed_at = graphene.DateTime(required=True)
    components = graphene.List(graphene.NonNull(GradingProgressComponent),required=True)


class GradingProgressQuery(graphene.ObjectType):
    my_grading_submission_progress = graphene.Field(GradingProgress,submission_id=graphene.ID(required=True),required=True)

    @staticmethod
    def resolve_my_grading_submission_progress(root,info,**values):
        return progress.overview(info.context,**values)
