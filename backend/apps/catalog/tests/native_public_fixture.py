# SPDX-License-Identifier: AGPL-3.0-only
"""Initialize only the disposable native catalog used by the public browser suite.

Run inside the pinned Saleor image. Never use this script against a deployment.
The source card JSON is read-only. Optional original artwork stays in the
    disposable media storage and is not packaged or relicensed.
"""
import base64
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

def add_source_art(product, path):
    """Optional original publisher art for this disposable fixture, stored as a file."""
    if urlsplit(os.environ.get('DATABASE_URL','')).path != '/fuzcake_native_catalog':
        raise SystemExit('Source art is restricted to the isolated catalog database.')
    from io import BytesIO
    from PIL import Image
    from django.core.files.base import ContentFile
    from saleor.product.models import ProductMedia
    raw=Path(path).read_bytes()
    if len(raw)>5*1024*1024:raise ValueError('Fixture art exceeds the byte bound.')
    with Image.open(BytesIO(raw)) as image:
        if image.format not in ('PNG','JPEG','WEBP') or image.width*image.height>16000000:
            raise ValueError('Fixture art is not a bounded still image.')
        image.verify()
    if not ProductMedia.objects.filter(product=product).exists():
        ProductMedia.objects.create(product=product,type='IMAGE',sort_order=0,image=ContentFile(raw,name='fuzcake-source-card.webp'),alt='Original card artwork, copyright Devsisters Corp.; source cookierunbraverse.com.')

def main():
    if urlsplit(os.environ.get('DATABASE_URL','')).path != '/fuzcake_native_catalog':
        raise SystemExit('This fixture requires its dedicated disposable database.')
    os.environ.setdefault('DJANGO_SETTINGS_MODULE','saleor.settings')
    sys.path.insert(0, '/app')
    import django
    django.setup()
    from django.db import transaction
    from django.utils import timezone
    from saleor.account.models import Address
    from saleor.channel.models import Channel
    from saleor.product.models import Category,ProductType,Product,ProductChannelListing,ProductVariant,ProductVariantChannelListing
    from saleor.product.search import update_products_search_vector
    from saleor.shipping.models import ShippingZone
    from saleor.warehouse.models import Warehouse,Stock
    from saleor.tax.models import TaxConfiguration
    raw=json.loads(Path('/checks/cards.json').read_text())['cardList']
    cards=[];seen=set()
    for row in raw:
        if row['card_name'] in seen or str(row.get('card_enable'))!='1':continue
        cards.append(row);seen.add(row['card_name'])
        if len(cards)==6:break
    gid=lambda kind,pk:base64.b64encode(f'{kind}:{pk}'.encode()).decode()
    with transaction.atomic():
        channel=Channel.objects.create(name='Fuzcake collection checks',slug='studio-vnd',currency_code='VND',default_country='VN',is_active=True)
        TaxConfiguration.objects.create(channel=channel)
        categories=[Category.objects.create(name=name,slug=slug) for name,slug in [('Cards','cards'),('Selected cards','selected-cards')]]
        kind=ProductType.objects.create(name='Collectible',slug='collectible',kind='NORMAL',is_shipping_required=True)
        address=Address.objects.create(street_address_1='18 Tophat Street',city='Fuzzy Future',country='VN')
        warehouse=Warehouse.objects.create(name='Fuzcake collection warehouse',slug='fuzcake-collection-warehouse',address=address)
        warehouse.channels.add(channel)
        zone=ShippingZone.objects.create(name='Fuzcake collection zone',countries=['VN'])
        zone.channels.add(channel);warehouse.shipping_zones.add(zone)
        products=[]
        for index,card in enumerate(cards):
            name=card['card_name'];amount=int(card['card_idx'])*10;category=categories[index%2]
            description={'blocks':[{'type':'paragraph','data':{'text':name+' is a collectible card in the fuzcake collection. Original artwork remains credited to Devsisters Corp.'}}]}
            product=Product.objects.create(name=name,slug='fuzcake-collection-'+str(card['card_idx']),product_type=kind,category=category,description=description,description_plaintext=name)
            variant=ProductVariant.objects.create(product=product,name='Standard',sku='FUZCAKE-PUBLIC-'+str(card['card_idx']),track_inventory=True)
            product.default_variant=variant;product.save(update_fields=['default_variant'])
            ProductChannelListing.objects.create(product=product,channel=channel,currency='VND',is_published=index<5,published_at=timezone.now(),visible_in_listings=True,available_for_purchase_at=timezone.now(),discounted_price_amount=amount)
            ProductVariantChannelListing.objects.create(variant=variant,channel=channel,currency='VND',price_amount=amount,discounted_price_amount=amount)
            Stock.objects.create(warehouse=warehouse,product_variant=variant,quantity=[32,4,0,32,4,0][index])
            products.append({'id':gid('Product',product.pk),'variantId':gid('ProductVariant',variant.pk),'name':name,'categoryId':gid('Category',category.pk),'amount':str(amount),'published':index<5,'sourceCardId':card['card_idx'],'sourceImageUrl':card['card_image']})
    # The pinned helper reads through Saleor's replica connection. It cannot see
    # rows still uncommitted on the writer connection.
    update_products_search_vector(list(Product.objects.values_list('pk',flat=True)))
    image=Path('/checks/card.webp')
    if image.exists():add_source_art(Product.objects.order_by('id').first(),image)
    print(json.dumps({'channel':'studio-vnd','productTypeId':gid('ProductType',kind.pk),'hasSourceMedia':image.exists(),'products':products}))

if __name__=='__main__':main()
