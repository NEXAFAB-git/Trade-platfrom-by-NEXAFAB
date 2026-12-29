from django.urls import path
from . import businesses

urlpatterns = [
    path("", businesses.business_collection, name="business-collection"),
    path("<str:business_id>/context", businesses.business_context, name="business-context"),
    path("<str:business_id>/members", businesses.list_members, name="business-members"),
    path("<str:business_id>/members/<str:membership_id>/revoke", businesses.revoke_member, name="business-member-revoke"),
    path("<str:business_id>/members/<str:membership_id>/role", businesses.change_member_role, name="business-member-role-change"),
]
