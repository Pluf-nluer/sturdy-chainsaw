# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated policy fixtures; never use this helper to initialize a deployment."""
from pathlib import Path
from django.conf import settings
from apps.accounts.models import User
from .content import load
from .models import Registry
from .services import publish


def policy_collection(scope='DEPLOYMENT'):
    root = settings.BASE_DIR/'fuzcake-data'
    if not root.is_dir():root = settings.BASE_DIR.parent/'fuzcake-data'
    return {'schemaVersion':1,'scope':scope,'documents':load(root/'catalog/policies.json','FUZCAKE')}


def prepare_policies(scope='DEPLOYMENT'):
    actor = User.objects.filter(username='policy_publisher').first()
    if actor is None:
        actor = User.objects.create_user('policy_publisher','policy.publisher@fuzcake.set',None,
                                         display_name='Policy Publisher',role='ADMIN',is_superuser=True)
    registry = Registry.objects.filter(scope=scope).first()
    view, revision, changed = publish(actor,policy_collection(scope),scope,registry.revision if registry else 0)
    return view, actor
