from django.urls import include, path
from identity import shipments
from . import health

urlpatterns = [
    path("health/live", health.live, name="health-live"),
    path("health/ready", health.ready, name="health-ready"),
    path("api/webhooks/vizion/<str:callback_token>", shipments.vizion_webhook, name="vizion-webhook"),
    path("api/auth/", include("identity.urls")),
    path("api/business/invitations/", include("identity.invitation_urls")),
    path("api/businesses/", include("identity.business_urls")),
    path("api/catalog/", include("identity.catalog_urls")),
]
