from django.urls import path
from . import invitations

urlpatterns = [
    path("create", invitations.create_invitation, name="business-invitation-create"),
    path("accept", invitations.accept_invitation, name="business-invitation-accept"),
    path("revoke", invitations.revoke_invitation, name="business-invitation-revoke"),
]
