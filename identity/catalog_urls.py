from django.urls import path
from . import catalog, exporters

urlpatterns = [
    path("products", catalog.product_collection, name="catalog-products"),
    path("categories", catalog.category_collection, name="catalog-categories"),
    path("hs-codes", catalog.hs_code_collection, name="catalog-hs-codes"),
    path("suppliers", catalog.public_supplier_search, name="public-supplier-search"),
    path("exporters", exporters.public_exporter_search, name="public-exporter-search"),
    path("suppliers/<str:business_id>/listings", catalog.public_supplier_listings, name="public-supplier-listings"),
]
