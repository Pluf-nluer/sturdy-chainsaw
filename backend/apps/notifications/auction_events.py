# SPDX-License-Identifier: AGPL-3.0-only
"""Separate broad auction activity from private winner/SCO obligations."""
from .services import emit


def auction_changed(row, action, actor_id=None):
    audience={'users':[row.owner_id], 'auction':str(row.pk),
        'subscriptions':[{'kind':'AUCTION','id':str(row.pk)}]}
    if actor_id: audience['exclude']=[actor_id]
    if action=='CREATED': audience['subscriptions'].append({'kind':'STORE','id':str(row.product.store_id)})
    title={'CREATED':'A followed shop published an auction','BID':'An auction has a new leading bid',
        'STARTED':'A followed auction has started','CLOSED':'An auction has ended',
        'PAY_SIMULATED':'Auction simulated payment updated'}.get(action,'Auction settlement updated')
    details = 'Open the auction for the current bids and result.'
    if row.credit_policy == row.CreditPolicy.SIMULATED:
        details += ' Settlement remains simulated.'
    emit(f'market-auction:{row.pk}:{row.revision}:{action}','AUCTIONS','AUCTION_'+action,title,
        f'{row.title}. {details}',
        f'/auction/{row.pk}',audience)


def offer_changed(offer, action=None):
    row=offer.auction
    kind=action or offer.status
    label={'OFFERED':'Second chance offer issued','PAYMENT_DUE':'An auction payment is due',
        'PAID_SIMULATED':'Auction simulated payment confirmed','DEADLINE_PASSED':'Auction payment deadline passed',
        'DECLINED':'Second chance offer declined','EXPIRED':'Second chance offer expired',
        'FAILED':'Auction nonpayment review completed','REVIEW_RELEASED':'Auction payment review released the credit hold','PAYMENT_DISPUTED':'An auction payment is under review'}.get(kind,'Your auction offer was updated')
    details = 'Review the relevant offer, fee and deadline in the auction.'
    if row.credit_policy != row.CreditPolicy.SIMULATED:
        if kind == 'DEADLINE_PASSED':
            details += ' The obligation is pending review.'
    else:
        details += ' Settlement remains simulated; no bank charge is recorded.'
    emit(f'market-offer:{offer.pk}:{kind}','AUCTIONS','AUCTION_OFFER_'+kind,label,
        details,
        f'/auction/{row.pk}',{'users':[offer.buyer_id,row.owner_id]})
