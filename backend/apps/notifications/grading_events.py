# SPDX-License-Identifier: AGPL-3.0-only
"""Transactional GradeSubmit inbox events with no evidence, notes or implicit activity."""
from .services import emit


def recorded(event, submission):
    """Notify only the real owner, excluding the actual actor and honoring preferences at delivery."""
    return emit(f'gradesubmit:{event.journey_id}:{event.revision}', 'GRADING',
        'GRADESUBMIT_'+event.kind, 'Your grading submission has an update',
        f'Submission {submission.pk} has a new recorded update. Review its timeline; this is not external provider verification.',
        '/grading', {'users':[submission.owner_id], 'exclude':[event.command.actor_id]})
