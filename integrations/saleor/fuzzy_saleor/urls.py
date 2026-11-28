# SPDX-License-Identifier: AGPL-3.0-only
"""Keep upstream routes and expose one app-authenticated inventory operation."""
from django.urls import path
from saleor.urls import urlpatterns as upstream
from .auction_stock import endpoint

urlpatterns = [path('marketplace/auction-stock/', endpoint)] + upstream
