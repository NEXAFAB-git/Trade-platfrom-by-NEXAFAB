from django.urls import path
from . import importers

urlpatterns = [
    path("<str:business_id>/importer-profile", importers.importer_profile, name="importer-profile"),
    path("<str:business_id>/sourcing-requirements", importers.sourcing_requirement_collection, name="importer-sourcing-requirements"),
    path("<str:business_id>/sourcing-requirements/<str:requirement_id>", importers.sourcing_requirement_detail, name="importer-sourcing-requirement-detail"),
]
