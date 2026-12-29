from django.urls import path
from . import catalog

urlpatterns = [
    path("products", catalog.product_collection, name="catalog-products"),
    path("categories", catalog.category_collection, name="catalog-categories"),
    path("hs-codes", catalog.hs_code_collection, name="catalog-hs-codes"),
    path("suppliers", catalog.public_supplier_search, name="public-supplier-search"),
    path("suppliers/<str:business_id>/listings", catalog.public_supplier_listings, name="public-supplier-listings"),
]
