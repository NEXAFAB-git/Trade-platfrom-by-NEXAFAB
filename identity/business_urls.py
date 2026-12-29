from django.urls import path
from . import businesses, catalog, company_verification, importers, rfqs

urlpatterns = [
    path("<str:business_id>/rfqs", rfqs.rfq_collection, name="rfq-collection"),
    path("<str:business_id>/rfqs/<str:rfq_id>", rfqs.rfq_detail, name="rfq-detail"),
    path("<str:business_id>/rfq-invitations", rfqs.supplier_rfq_invitations, name="supplier-rfq-invitations"),
    path("<str:business_id>/rfq-invitations/<str:rfq_id>/response", rfqs.respond_to_rfq_invitation, name="supplier-rfq-invitation-response"),
    path("<str:business_id>/rfqs/<str:rfq_id>/quotes", rfqs.rfq_quotes, name="rfq-quotes"),
    path("<str:business_id>/importer-profile", importers.importer_profile, name="importer-profile"),
    path("<str:business_id>/sourcing-requirements", importers.sourcing_requirement_collection, name="importer-sourcing-requirements"),
    path("<str:business_id>/sourcing-requirements/<str:requirement_id>", importers.sourcing_requirement_detail, name="importer-sourcing-requirement-detail"),
    path("<str:business_id>/supplier-profile", catalog.supplier_profile, name="supplier-profile"),
    path("<str:business_id>/supplier-listings", catalog.supplier_listing_collection, name="supplier-listings"),
    path("<str:business_id>/supplier-listings/<str:listing_id>", catalog.supplier_listing_detail, name="supplier-listing-detail"),
    path("<str:business_id>/supplier-listings/<str:listing_id>/offers", catalog.supplier_listing_offer_collection, name="supplier-listing-offers"),
    path("<str:business_id>/profile/update", company_verification.update_company_profile, name="business-profile-update"),
    path("<str:business_id>/verification", company_verification.company_verification_status, name="business-verification-status"),
    path("<str:business_id>/verification/documents", company_verification.upload_company_document, name="business-verification-document-upload"),
    path("<str:business_id>/verification/documents/<str:document_id>", company_verification.download_company_document, name="business-verification-document-download"),
    path("<str:business_id>/verification/submit", company_verification.submit_company_verification, name="business-verification-submit"),
    path("platform/verification/queue", company_verification.reviewer_queue, name="platform-verification-queue"),
    path("platform/verification/<str:business_id>/decision", company_verification.review_company, name="platform-verification-decision"),
    path("", businesses.business_collection, name="business-collection"),
    path("<str:business_id>/context", businesses.business_context, name="business-context"),
    path("<str:business_id>/members", businesses.list_members, name="business-members"),
    path("<str:business_id>/members/<str:membership_id>/revoke", businesses.revoke_member, name="business-member-revoke"),
    path("<str:business_id>/members/<str:membership_id>/role", businesses.change_member_role, name="business-member-role-change"),
]
