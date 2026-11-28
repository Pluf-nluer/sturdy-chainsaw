# SPDX-License-Identifier: AGPL-3.0-only
"""Domain records emit transactional outbox entries; no notification from telemetry."""
import hashlib
import json
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from .services import emit
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, SellerOrderWorkEvent, DemoShipmentEvent, OrderCancellationEvent, OrderGovernanceEvent, OrderCarrierChangeEvent, FuzcakeDelivery, FuzcakeDeliveryEvent
from apps.stores.models import SellerApplicationEvent, StoreStatusEvent
from apps.commerce.models import WalletPaymentEvent
from apps.fuzcake.models import ProductReviewEvent
from apps.auctions.models import AuctionPreview


def order_audience(row):
    sellers=list(OrderSellerEntitlement.objects.filter(placement=row).values_list('seller_id',flat=True))
    return {'users':[row.user_id]+sellers,'targets':{str(uid):'/seller' for uid in sellers if uid!=row.user_id}}


def slice_audience(row, entitlement):
    if not entitlement:return order_audience(row)
    return {'users':[row.user_id,entitlement.seller_id],
        'targets':{str(entitlement.seller_id):'/seller'} if entitlement.seller_id!=row.user_id else {}}


@receiver(post_save,sender=OrderCarrierChangeEvent)
def carrier_change_saved(sender,instance,created=False,raw=False,**kwargs):
    """Notify only the buyer/current historical seller; never broadcast a proposal."""
    if raw or not created:return
    change=instance.change;ent=change.entitlement;order=ent.placement
    recipients=[order.user_id]
    if ent.store.owner_id==ent.seller_id:recipients.append(ent.seller_id)
    titles={'PENDING':'Please review a delivery change','ACCEPTED':'The buyer approved the delivery change',
        'DECLINED':'The buyer declined the delivery change','WITHDRAWN':'The seller withdrew the delivery change'}
    emit(f'carrier-change:{change.pk}:{instance.status}','ORDERS','CARRIER_CHANGE_'+instance.status,titles[instance.status],
        'Open the order to review the delivery service, fee payer and seller’s reason. A new service applies only after the buyer approves it.',
        f'/order/{order.pk}',{'users':recipients,'exclude':[instance.actor_id],
            'targets':{str(ent.seller_id):'/seller'} if ent.seller_id!=order.user_id else {}})


def order_state(row):
    snap=row.snapshot or {}
    return [row.state,snap.get('status'),snap.get('is_paid'),snap.get('charge_status')]


@receiver(pre_save,sender=OrderPlacement)
def capture_order(sender,instance,raw=False,**kwargs):
    if raw:return
    old=sender.objects.filter(pk=instance.pk).first() if instance.pk else None
    instance._notification_previous=order_state(old) if old else None


@receiver(post_save,sender=OrderPlacement)
def order_saved(sender,instance,raw=False,**kwargs):
    if raw:return
    if instance.state not in ('CREATED','CREATED_REVIEW_REQUIRED','REJECTED'):return
    state=order_state(instance)
    if state==getattr(instance,'_notification_previous',None):return
    stamp=json.dumps([state,(instance.snapshot or {}).get('updated_at'),str(instance.updated_at)],default=str)
    digest=hashlib.sha256(stamp.encode()).hexdigest()
    emit(f'order:{instance.pk}:{digest}','ORDERS','ORDER_STATUS_CHANGED','Your order has an update',
        'Order or observed payment status has changed. Open the relevant account area for current details.',
        '/cart' if instance.state=='REJECTED' else f'/order/{instance.pk}',order_audience(instance))


@receiver(post_save,sender=OrderSellerEntitlement)
def seller_order(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    emit(f'seller-order:{instance.pk}','ORDERS','SELLER_ORDER_ASSIGNED','A new order needs your shop',
        'Open Seller studio to review your shop’s order items.','/seller',{'users':[instance.seller_id]})


@receiver(post_save,sender=SellerOrderWorkEvent)
def seller_work(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    if instance.work.shipment_id and FuzcakeDelivery.objects.filter(shipment_id=instance.work.shipment_id).exists():return
    # A delivery agreement can invalidate an untouched NEW work form without
    # advancing preparation. Its own event notifies the relevant counterparty.
    if instance.status=='NEW':return
    previous=sender.objects.filter(work=instance.work,id__lt=instance.pk).order_by('-id').first()
    if previous and previous.status==instance.status:return
    row=instance.work.entitlement.placement
    emit(f'seller-work:{instance.pk}','ORDERS','ORDER_PREPARATION_CHANGED','Order preparation updated',
        f'Shop preparation status: {instance.status.replace("_"," ").lower()}. Open the order for details.',f'/order/{row.pk}',slice_audience(row,instance.work.entitlement))


@receiver(post_save,sender=DemoShipmentEvent)
def shipment(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    if FuzcakeDelivery.objects.filter(shipment_id=instance.shipment_id).exists():return
    row=instance.shipment.placement
    emit(f'shipment:{instance.pk}','ORDERS','SHIPMENT_STATUS_CHANGED','Delivery record updated',
        f'Delivery record status: {instance.status.replace("_"," ").lower()}. Review its source and tracking details in the order.',f'/order/{row.pk}',slice_audience(row,instance.shipment.entitlement))


@receiver(post_save,sender=FuzcakeDeliveryEvent)
def fuzcake_delivery_event(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    row=instance.delivery;ent=row.entitlement;order=ent.placement
    users=[order.user_id]
    if ent.store.owner_id==ent.seller_id:users.append(ent.seller_id)
    label={'REQUESTED':'A fuzcake Delivery pickup is arranged','CANCELED':'The fuzcake Delivery pickup was canceled',
        'DELIVERY_CHANGED':'The earlier fuzcake Delivery pickup was canceled',
        'CORRECTION':'fuzcake Delivery corrected a parcel record'}.get(instance.kind,'fuzcake Delivery has a parcel update')
    audience={'users':users,'exclude':[instance.actor_id],
        'targets':{str(order.user_id):f'/order/{order.pk}',**({str(ent.seller_id):'/seller'} if ent.seller_id!=order.user_id else {})}}
    if instance.kind=='REQUESTED':audience['admin_permission']='commerce.manage_fuzcake_delivery'
    emit(f'fuzcake-delivery:{row.pk}:{instance.revision}','ORDERS','FUZCAKE_DELIVERY_'+instance.kind,label,
        'Open the order to see the tracking number, current delivery fee and parcel progress. Delivery fees are paid to the carrier outside checkout.',
        '/admin',audience)


@receiver(post_save,sender=OrderCancellationEvent)
@receiver(post_save,sender=OrderGovernanceEvent)
def order_review(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    row=instance.request.placement if sender is OrderCancellationEvent else instance.placement
    entitlement=instance.request.entitlement if sender is OrderCancellationEvent else (instance.complaint.entitlement if instance.complaint_id else None)
    emit(f'{sender._meta.label_lower}:{instance.pk}','ORDERS','ORDER_REVIEW_UPDATED','Order review updated',
        'A cancellation, complaint or payment-governance record was updated. Open the order for authorized details.',f'/order/{row.pk}',slice_audience(row,entitlement))


@receiver(post_save,sender=SellerApplicationEvent)
def application(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    audience={'users':[instance.application.user_id]}
    if instance.status=='PENDING':audience['admin_permission']='stores.review_sellerapplication'
    audience['targets']={str(instance.application.user_id):'/seller'}
    emit(f'seller-application:{instance.pk}','ACCOUNT','SELLER_APPLICATION_UPDATED','Seller application updated',
        'A seller application was submitted or reviewed. Open the relevant account area for authorized details.','/admin',audience)


@receiver(post_save,sender=StoreStatusEvent)
def store_status(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    emit(f'store-status:{instance.pk}','ACCOUNT','STORE_STATUS_CHANGED','Your shop status changed',
        'Shop availability or moderation status has changed. Open Seller studio to review it.','/seller',{'users':[instance.store.owner_id]})


@receiver(pre_save,sender=AuctionPreview)
def capture_preview(sender,instance,raw=False,**kwargs):
    if raw:return
    old=sender.objects.filter(pk=instance.pk).values('status','revision').first()
    instance._notification_previous=old


@receiver(post_save,sender=AuctionPreview)
def preview_saved(sender,instance,raw=False,**kwargs):
    if raw:return
    old=getattr(instance,'_notification_previous',None)
    if old=={'status':instance.status,'revision':instance.revision}:return
    emit(f'preview:{instance.pk}:{instance.revision}','AUCTIONS','AUCTION_PREVIEW_UPDATED','Followed auction preview updated',
        'A configuration preview changed. This is separate from bidding auctions.',f'/auction-preview/{instance.pk}',
        {'subscriptions':[{'kind':'PREVIEW','id':str(instance.pk)}],'users':[instance.owner_id]})


from apps.auctions.models import AuctionPreviewFollow
from .models import Subscription


@receiver(post_save,sender=AuctionPreviewFollow)
def legacy_preview_subscription(sender,instance,raw=False,**kwargs):
    if raw:return
    if instance.active:
        Subscription.objects.get_or_create(user_id=instance.owner_id,kind='PREVIEW',object_id=str(instance.preview_id),
            defaults={'label':instance.preview.title,'target':f'/auction-preview/{instance.preview_id}'})
    else:
        Subscription.objects.filter(user_id=instance.owner_id,kind='PREVIEW',object_id=str(instance.preview_id)).delete()


@receiver(post_save,sender=ProductReviewEvent)
def product_review_event(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    row=instance.review;users=[];targets={}
    if instance.kind=='CREATED':
        if row.entitlement_id and row.entitlement.store.owner_id==row.entitlement.seller_id:
            users.append(row.entitlement.seller_id);targets[str(row.entitlement.seller_id)]='/seller'
        title='A customer reviewed a purchased product'
    else:
        users.append(row.author_id);targets[str(row.author_id)]=f'/order/{row.placement_id}'
        if instance.kind.startswith('REPLY_') and row.entitlement_id and row.entitlement.store.owner_id==row.entitlement.seller_id:
            users.append(row.entitlement.seller_id);targets[str(row.entitlement.seller_id)]='/seller'
        title='The seller responded to your product review' if instance.kind=='REPLIED' else 'Product review visibility was updated'
    emit(f'product-review:{row.pk}:{instance.revision}','ORDERS','PRODUCT_REVIEW_'+instance.kind,title,
        'Open your purchase or seller workspace to review the update. Ratings and review text stay unchanged after submission.',
        '/seller',{'users':users,'exclude':[instance.actor_id],'targets':targets})


@receiver(post_save,sender=WalletPaymentEvent)
def wallet_payment_event(sender,instance,created=False,raw=False,**kwargs):
    if raw or not created:return
    row=instance.payment;buyer=row.buyer_wallet.user_id;seller=row.seller_wallet.user_id
    users=[buyer]
    if instance.kind not in ('RESERVED','VOIDED') and row.store.owner_id==seller:users.append(seller)
    label={'RESERVED':'Order credit was reserved','CREATED':'Your order credit is held',
        'VOIDED':'Your order credit reservation was released','REFUNDED':'Your order credit was returned','BUYER_RECEIPT':'Receipt was confirmed for your wallet order','DISPUTE_OPENED':'Automatic release of order credit was paused'}.get(instance.kind,'Your order credit was transferred to the seller')
    emit(f'wallet-payment:{row.pk}:{instance.revision}','ORDERS','WALLET_PAYMENT_'+instance.kind,label,
        'Open the order to see the test-credit payment status. No bank payment has been made.',
        f'/order/{row.placement_id}',{'users':users,'exclude':[instance.actor_id] if instance.actor_id else [],'targets':{str(seller):'/seller'}})
