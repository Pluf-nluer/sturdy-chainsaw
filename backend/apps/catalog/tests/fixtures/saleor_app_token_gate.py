# SPDX-License-Identifier: BSD-3-Clause
# Extracted unchanged from Saleor 3.23.44 graphql/app/dataloaders/utils.py.
# See LICENSES/SALEOR_BSD_3_CLAUSE.txt for upstream copyright and license.
# https://github.com/saleor/saleor/blob/3.23.44/saleor/graphql/app/dataloaders/utils.py
from __future__ import annotations

def promise_app(context: SaleorContext) -> Promise[App | None]:
    auth_token = get_token_from_request(context)
    if not auth_token or len(auth_token) != 30:
        return Promise.resolve(None)
    return AppByTokenLoader(context).load(auth_token)
