# SPDX-License-Identifier: AGPL-3.0-only
"""Composable username character rules; lengths count Unicode code points."""
import re

PRESETS = {'EN_CHARACTERS_ONLY', 'NUMBER_ONLY', 'EXCLUDE_SPECIAL_CHARACTERS', 'ALLOW_EMOJI'}


def validate_presets(raw):
    """Parse comma-separated settings and reject unknown or contradictory options."""
    values = {item.strip() for item in raw.split(',') if item.strip()}
    if values - PRESETS:
        raise ValueError('Unknown username preset')
    if 'EN_CHARACTERS_ONLY' in values and 'NUMBER_ONLY' in values:
        raise ValueError('Letter-only and number-only presets conflict')
    if 'ALLOW_EMOJI' in values and values - {'ALLOW_EMOJI'}:
        raise ValueError('Emoji allowance conflicts with restrictive presets')
    return values


def valid_username(value, raw):
    """Apply restrictive presets by intersection; emoji alone extends the base alphabet."""
    values = validate_presets(raw)
    if 'ALLOW_EMOJI' in values:
        # Explicit code-point subset; multi-code-point emoji sequences are excluded.
        return all(re.fullmatch('[A-Za-z0-9_]', c) or
                   0x1F300 <= ord(c) <= 0x1FAFF or 0x2600 <= ord(c) <= 0x27BF for c in value)
    if not values:
        return bool(re.fullmatch('[A-Za-z0-9_]+', value))
    return all((not ('EN_CHARACTERS_ONLY' in values) or bool(re.fullmatch('[A-Za-z]+', value)),
                not ('NUMBER_ONLY' in values) or bool(re.fullmatch('[0-9]+', value)),
                not ('EXCLUDE_SPECIAL_CHARACTERS' in values) or value.isalnum()))


def username_guidance(raw):
    """Explain the validated character combination without exposing preset names."""
    values = validate_presets(raw)
    if 'EN_CHARACTERS_ONLY' in values:return 'Use English letters only.'
    if 'NUMBER_ONLY' in values:return 'Use numbers only.'
    if 'EXCLUDE_SPECIAL_CHARACTERS' in values:return 'Use letters and numbers without spaces or punctuation.'
    if 'ALLOW_EMOJI' in values:return 'Use English letters, numbers, underscores or supported emoji.'
    return 'Use English letters, numbers or underscores.'
