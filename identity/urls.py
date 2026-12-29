from django.urls import path
from . import businesses, invitations, views

urlpatterns = [
    path("csrf", views.csrf, name="auth-csrf"),
    path("register", views.register, name="auth-register"),
    path("verify-email", views.verify_email, name="auth-verify-email"),
    path("resend-verification", views.resend_verification, name="auth-resend-verification"),
    path("login", views.login, name="auth-login"),
    path("logout", views.logout, name="auth-logout"),
    path("me", views.me, name="auth-me"),
    path("businesses", businesses.my_businesses, name="my-businesses"),
    path("businesses/<str:business_id>/permissions", businesses.business_permissions, name="business-permissions"),
    path("businesses/<str:business_id>/members", businesses.business_members, name="business-members"),
    path("password-reset/request", views.password_reset_request, name="auth-password-reset-request"),
    path("password-reset/confirm", views.password_reset_confirm, name="auth-password-reset-confirm"),
    path("businesses/<str:business_id>/invitations", invitations.list_invitations, name="business-invitations-list"),
    path("businesses/<str:business_id>/invitations/create", invitations.create_invitation, name="business-invitations-create"),
    path("businesses/<str:business_id>/invitations/<str:invitation_id>/revoke", invitations.revoke_invitation, name="business-invitations-revoke"),
    path("businesses/<str:business_id>/invitations/<str:invitation_id>/resend", invitations.resend_invitation, name="business-invitations-resend"),
    path("invitations/status", invitations.invitation_status, name="invitation-status"),
    path("invitations/accept", invitations.accept_invitation, name="invitation-accept"),
]
