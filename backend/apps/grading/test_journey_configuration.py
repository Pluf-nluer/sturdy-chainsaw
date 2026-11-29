# SPDX-License-Identifier: AGPL-3.0-only
"""Fail closed on operator configuration, keeping profile changes atomic."""
import os
from unittest.mock import patch
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from apps.core.policy import load_policy


class GradeSubmitPolicyTests(SimpleTestCase):
    def test_default_disabled_and_every_public_bound_is_validated(self):
        policy=load_policy()['grading_journey']
        self.assertFalse(policy['enabled']);self.assertFalse(policy['fuzcake_delegation_enabled'])
        for suffix,value in (('ENABLED','invalid'),('FUZCAKE_DELEGATION_ENABLED','invalid'),('PAGE_SIZE','0'),('PAGE_SIZE','101'),
                             ('MAX_EVENTS','49'),('MAX_EVENTS','10001'),('MAX_AFFECTED','0'),('MAX_AFFECTED','101'),
                             ('LOOKBACK_DAYS','0'),('TEXT_MAX_LENGTH','99'),('DETAIL_RETENTION_DAYS','0'),('CLEANUP_BATCH_SIZE','501')):
            with self.subTest(suffix=suffix,value=value),patch.dict(os.environ,{'POLICY_GRADING_JOURNEY_'+suffix:value}),self.assertRaises(ImproperlyConfigured):
                load_policy()
