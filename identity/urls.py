from django.urls import path
from . import views

urlpatterns = [
    path("csrf", views.csrf, name="auth-csrf"),
    path("register", views.register, name="auth-register"),
    path("verify-email", views.verify_email, name="auth-verify-email"),
    path("resend-verification", views.resend_verification, name="auth-resend-verification"),
    path("login", views.login, name="auth-login"),
    path("logout", views.logout, name="auth-logout"),
    path("me", views.me, name="auth-me"),
    path("password-reset/request", views.password_reset_request, name="auth-password-reset-request"),
    path("password-reset/confirm", views.password_reset_confirm, name="auth-password-reset-confirm"),
]
