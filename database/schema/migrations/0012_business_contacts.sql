-- Shared business contact directory with independent importer/exporter assignments.
-- Existing supplier contact fields remain for backward compatibility during transition.

CREATE TABLE IF NOT EXISTS impex_business_contact (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  full_name text NOT NULL,
  job_title text NULL,
  department text NULL,
  email text NULL,
  phone text NULL,
  notes text NULL,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, business_id),
  CHECK (length(btrim(full_name)) > 0),
  CHECK (email IS NULL OR length(email) <= 254),
  CHECK (phone IS NULL OR length(phone) <= 40)
);
CREATE INDEX IF NOT EXISTS idx_impex_business_contact_business_status
  ON impex_business_contact(business_id, status, full_name, id);

CREATE TABLE IF NOT EXISTS impex_business_contact_assignment (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  contact_id text NOT NULL,
  business_role text NOT NULL CHECK (business_role IN ('importer','exporter')),
  responsibility text NOT NULL,
  visibility text NOT NULL DEFAULT 'business'
    CHECK (visibility IN ('internal','business','public')),
  is_primary boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (contact_id,business_id)
    REFERENCES impex_business_contact(id,business_id) ON DELETE RESTRICT,
  UNIQUE (business_id, contact_id, business_role),
  CHECK (length(btrim(responsibility)) > 0)
);
CREATE INDEX IF NOT EXISTS idx_impex_contact_assignment_role_visibility
  ON impex_business_contact_assignment(business_id,business_role,visibility,status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_contact_public_primary_per_role
  ON impex_business_contact_assignment(business_id,business_role)
  WHERE visibility='public' AND is_primary=true AND status='active';

-- Reconcile legacy role rows against the actual profile lifecycle. Never infer
-- publication from existence: draft profiles are inactive, not publicly active.
UPDATE impex_business_trade_role r
SET status = CASE
  WHEN s.publication_status='published' THEN 'active'
  WHEN s.publication_status='suspended' THEN 'suspended'
  ELSE 'inactive'
END,
updated_at=now()
FROM impex_supplier_profile s
WHERE r.business_id=s.business_id AND r.role='supplier';

UPDATE impex_business_trade_role r
SET status = CASE
  WHEN p.profile_status='active' THEN 'active'
  WHEN p.profile_status='suspended' THEN 'suspended'
  ELSE 'inactive'
END,
updated_at=now()
FROM impex_importer_profile p
WHERE r.business_id=p.business_id AND r.role='importer';

-- Preserve existing public exporter contacts without duplicating the Business
-- identity. Only profiles explicitly classified as exporters are backfilled.
INSERT INTO impex_business_contact
  (id,business_id,full_name,department,email,phone,status)
SELECT
  'legacy-export-contact-' || s.business_id,
  s.business_id,
  COALESCE(NULLIF(btrim(s.public_name),''),b.name),
  'Sales',
  NULLIF(btrim(s.contact_email),''),
  NULLIF(btrim(s.contact_phone),''),
  'active'
FROM impex_supplier_profile s
JOIN impex_buyer_business b ON b.id=s.business_id
WHERE s.supplier_type='exporter'
  AND (NULLIF(btrim(s.contact_email),'') IS NOT NULL
       OR NULLIF(btrim(s.contact_phone),'') IS NOT NULL)
ON CONFLICT (id) DO NOTHING;

INSERT INTO impex_business_contact_assignment
  (id,business_id,contact_id,business_role,responsibility,visibility,is_primary,status)
SELECT
  'legacy-export-assignment-' || s.business_id,
  s.business_id,
  'legacy-export-contact-' || s.business_id,
  'exporter',
  'General export enquiries',
  'public',
  true,
  'active'
FROM impex_supplier_profile s
JOIN impex_business_contact c
  ON c.id='legacy-export-contact-' || s.business_id
 AND c.business_id=s.business_id
WHERE s.supplier_type='exporter'
ON CONFLICT (id) DO NOTHING;
