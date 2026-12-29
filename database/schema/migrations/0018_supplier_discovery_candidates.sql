-- Private, evidence-backed external supplier candidates and reviewed source registry.
CREATE TABLE IF NOT EXISTS impex_supplier_source_registry (
  id text PRIMARY KEY,
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  source_type text NOT NULL,
  source_url text NOT NULL,
  allowed_domains jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(allowed_domains)='array'),
  country_code char(2) NULL,
  province text NULL,
  city text NULL,
  data_use_status text NOT NULL DEFAULT 'not_reviewed'
    CHECK (data_use_status IN ('not_reviewed','internal_use_only','contact_permitted','redistribution_authorized','restricted')),
  terms_evidence_url text NULL,
  terms_reviewed_at timestamptz NULL,
  terms_reviewed_by text NULL,
  source_notes text NULL,
  source_snapshot_date date NULL,
  is_active boolean NOT NULL DEFAULT true,
  last_checked_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO impex_supplier_source_registry
  (id,code,name,source_type,source_url,allowed_domains,country_code,province,city,
   data_use_status,source_notes,source_snapshot_date)
VALUES
 ('src-tdap-hems-2025','tdap_hems_exhibitors_2025','TDAP HEMS Exhibitors Directory',
  'government_exhibitor_directory','https://hems.tdap.gov.pk/exhibitors-directory/',
  '["hems.tdap.gov.pk"]'::jsonb,'PK',NULL,NULL,'not_reviewed',
  'TDAP HEMS public exhibitor directory states 175 exhibitors and contains company-submitted sector, website, address, email, certification and profile details. Exhibitor participation is not independent manufacturer or quality verification.',
  '2025-04-17'),
 ('src-gcci-members-2025','gcci_general_body_members_2025','Gujranwala Chamber General Body Members (2025-11-30)',
  'chamber_member_list','https://www.gcci.org.pk/uploads/general_body/205ac49945db664d7163575437c121d4.pdf',
  '["gcci.org.pk"]'::jsonb,'PK','Punjab','Gujranwala','not_reviewed',
  'Official GCCI member list snapshot dated 30 November 2025. Membership and declared business type are not proof of current operations, manufacturing capacity or export readiness.',
  '2025-11-30'),
 ('src-gcci-verification','gcci_member_verification','Gujranwala Chamber Member Verification',
  'chamber_member_verification','https://gcci.org.pk/membership/3-membersverification',
  '["gcci.org.pk"]'::jsonb,'PK','Punjab','Gujranwala','not_reviewed',
  'Official membership-number lookup. Requires individual membership number; membership is not manufacturer verification.',
  NULL),
 ('src-scci-directory','scci_members_directory','Sialkot Chamber Members Directory',
  'chamber_member_directory','https://scci.com.pk/members-directory/',
  '["scci.com.pk"]'::jsonb,'PK','Punjab','Sialkot','not_reviewed',
  'Official searchable member-firm directory. Chamber membership is not proof of manufacturing capacity or current export readiness.',
  NULL),
 ('src-scci-general-body','scci_general_body_members','Sialkot Chamber General Body Members',
  'chamber_member_list','https://scci.com.pk/general-body-members/',
  '["scci.com.pk"]'::jsonb,'PK','Punjab','Sialkot','not_reviewed',
  'Official page provides a downloadable general-body member list. Membership is not proof of manufacturing capacity.',
  NULL),
 ('src-manual-submission','manual_business_submission','Buyer-entered Supplier Candidate',
  'user_submitted','https://nexafab.pk/',
  '[]'::jsonb,'PK',NULL,NULL,'contact_permitted',
  'Business information manually entered by the importing buyer. Buyer remains responsible for the source and evidence supplied.',
  NULL)
ON CONFLICT (code) DO NOTHING;

CREATE TABLE IF NOT EXISTS impex_supplier_candidate (
  id text PRIMARY KEY,
  buyer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  source_registry_id text NOT NULL REFERENCES impex_supplier_source_registry(id) ON DELETE RESTRICT,
  source_record_id text NULL,
  company_name text NOT NULL,
  normalized_company_name text NOT NULL,
  website text NULL,
  website_domain text NULL,
  country_code char(2) NOT NULL,
  province text NULL,
  city text NULL,
  supplier_type text NULL CHECK (supplier_type IS NULL OR supplier_type IN
    ('manufacturer','trader','distributor','exporter','service_provider','unknown')),
  product_categories jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(product_categories)='array'),
  hs_codes jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(hs_codes)='array'),
  public_business_email text NULL,
  manufacturer_claimed boolean NOT NULL DEFAULT false,
  employee_count integer NULL CHECK (employee_count IS NULL OR employee_count BETWEEN 1 AND 1000000),
  year_established integer NULL CHECK (year_established IS NULL OR year_established BETWEEN 1800 AND 2100),
  certifications jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(certifications)='array'),
  profile_summary text NULL,
  source_record_url text NULL,
  evidence_url text NULL,
  source_accessed_at timestamptz NOT NULL DEFAULT now(),
  source_data_status text NOT NULL DEFAULT 'source_review_required'
    CHECK (source_data_status IN ('source_review_required','internal_research','contact_approved','rejected','linked')),
  review_notes text NULL,
  linked_supplier_business_id text NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  created_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_supplier_candidate_source_record
  ON impex_supplier_candidate(buyer_business_id,source_registry_id,source_record_id)
  WHERE source_record_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_impex_supplier_candidate_business_status
  ON impex_supplier_candidate(buyer_business_id,source_data_status,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_candidate_location
  ON impex_supplier_candidate(buyer_business_id,country_code,province,city);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_candidate_domain
  ON impex_supplier_candidate(buyer_business_id,website_domain)
  WHERE website_domain IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_impex_supplier_candidate_name
  ON impex_supplier_candidate(buyer_business_id,normalized_company_name);

CREATE TABLE IF NOT EXISTS impex_supplier_candidate_event (
  id text PRIMARY KEY,
  candidate_id text NOT NULL REFERENCES impex_supplier_candidate(id) ON DELETE RESTRICT,
  actor_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  actor_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  action text NOT NULL,
  from_status text NULL,
  to_status text NULL,
  notes text NULL,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata)='object'),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_candidate_event_history
  ON impex_supplier_candidate_event(candidate_id,created_at DESC,id);

CREATE OR REPLACE FUNCTION impex_prevent_supplier_candidate_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'supplier candidate events are append-only';
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_supplier_candidate_event_no_update ON impex_supplier_candidate_event;
CREATE TRIGGER trg_impex_supplier_candidate_event_no_update
  BEFORE UPDATE OR DELETE ON impex_supplier_candidate_event
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_supplier_candidate_event_mutation();
