from django.urls import include, path
urlpatterns = [
    path("api/auth/", include("identity.urls")),
    path("api/business/invitations/", include("identity.invitation_urls")),
]
