# SPDX-License-Identifier: AGPL-3.0-only
"""Complete the explicitly confirmed Builtin profile without rotating credentials."""
import os
from pathlib import Path
from env_files import read_env, write_lines

KEYS = (
    'POLICY_GRADING_GUIDE_ENABLED', 'POLICY_SELLER_ORDERS_ENABLED',
    'POLICY_GRADING_SUBMISSIONS_ENABLED', 'POLICY_GRADING_RECEIPTS_ENABLED',
    'POLICY_GRADING_BATCHES_ENABLED', 'POLICY_GRADING_CASES_ENABLED',
    'POLICY_GRADING_RESULTS_ENABLED', 'POLICY_GRADING_RESULTS_MANUAL_ENABLED',
    'POLICY_MANUAL_OPERATIONS_ENABLED', 'POLICY_WAREHOUSE_ENABLED',
    'POLICY_SELLER_DELIVERY_ENABLED', 'POLICY_CARRIER_CHANGES_ENABLED', 'POLICY_FUZCAKE_DELIVERY_ENABLED',
    # Shared ledger gate is required even for actual MANUAL seller handovers.
    'POLICY_DEMO_SHIPPING_ENABLED',
    'POLICY_ORDERS_COD_ENABLED', 'POLICY_ORDERS_HISTORY_ENABLED',
    'POLICY_ACTIVITY_STATISTICS_ENABLED', 'POLICY_ACTIVITY_COLLECTION_ENABLED',
    'POLICY_ACTIVITY_SEARCH_HISTORY_ENABLED', 'POLICY_ACTIVITY_PRODUCT_VIEW_HISTORY_ENABLED',
    'POLICY_ACTIVITY_PRODUCT_VIEWING_TIME_ENABLED',
    'POLICY_BUYING_REQUESTS_ENABLED', 'POLICY_PRODUCT_REVIEWS_ENABLED',
)
# Required by load_policy when submissions or COD are enabled. These workflow
# instructions do not assert payment, cash collection, receipt, grading or custody.
REQUIRED_TEXT = {
    'POLICY_ORDERS_COD_INSTRUCTIONS':
        'Cash on delivery: placing an order does not confirm payment or cash collection. '
        'Pay for the items on delivery under the agreed seller terms. '
        'Recipient-paid carrier charges are paid separately to the carrier where applicable.', 
    'POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS':
        'Builtin setup workflow: contact the platform operator to agree intake before sending cards. '
        'Record card details and the selected service; do not send cards to a sample address.',
    'POLICY_GRADING_SUBMISSIONS_RESPONSIBILITY_NOTICE':
        'Builtin setup workflow: service terms and custody require explicit agreement and operator records. '
        'No receipt, grading result, insurance, payment or physical custody is confirmed by creating a submission.',
}


def workflow_updates(current):
    """Plan workflow defaults without writing a file or changing acknowledgement."""
    updates = {key: 'true' for key in KEYS}
    for key, default in REQUIRED_TEXT.items():
        # Compose accepts quoted empty values; treat them as missing instructions.
        value = current.get(key, '').strip()
        if len(value) >= 2 and value[0] in ('"', "'") and value[-1] == value[0]:
            value = value[1:-1].strip()
        if not value:
            updates[key] = default
    return updates


def configure(root):
    if os.environ.get('CXTRA_BUILTIN_ACK') != 'ENABLE_BUILTIN_WORKFLOWS':
        raise ValueError('Builtin workflow configuration requires the bootstrap acknowledgement.')
    path = root / '.env'
    lines = path.read_text().splitlines()
    current = read_env(path)
    updates = workflow_updates(current)
    for key, value in updates.items():
        if key in current:
            lines = [key + '=' + value if line.split('=', 1)[0].strip() == key else line for line in lines]
        else:
            lines.append(key + '=' + value)
    write_lines(path, lines)
    return len(updates)


if __name__ == '__main__':
    configure(Path('/workspace'))
    print('Builtin grading, manual storage, seller delivery/shipment records and unpaid COD ordering configured, including required workflow instructions. Payment/cash collection, custody and results require explicit records.')
