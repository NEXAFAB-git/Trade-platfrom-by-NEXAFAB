from __future__ import annotations

import csv
import os
import tempfile
import unittest
import uuid
from io import StringIO

os.environ.setdefault("DJANGO_SETTINGS_MODULE","impex.settings")
import django
django.setup()

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection


class TariffImportCommandTests(unittest.TestCase):
    def setUp(self):
        self.source_code="test_fbr_"+uuid.uuid4().hex[:16]
        self.source_id=str(uuid.uuid4())
        self.version="test-"+uuid.uuid4().hex[:12]
        self.tariff_line="9900"+uuid.uuid4().hex[:6].upper().translate(str.maketrans("ABCDEF","123456"))
        self.hs_code=self.tariff_line[:4]
        self.csv_path=None
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_tariff_source_registry
                   (id,code,name,jurisdiction_country,source_url,allowed_domains,data_use_status,
                    terms_evidence_url,terms_reviewed_at,terms_reviewed_by,is_active)
                   VALUES (%s,%s,'Synthetic FBR test source','PK','https://fbr.gov.pk/',
                           '[\"fbr.gov.pk\"]'::jsonb,'public_official',
                           'https://fbr.gov.pk/test-review',now(),'test-reviewer',true)""",
                [self.source_id,self.source_code])

    def tearDown(self):
        # Tariff source schedules/components are intentionally immutable and append-only.
        # The local validation database is disposable; retain the synthetic audit fixtures there.
        if self.csv_path and os.path.exists(self.csv_path):
            os.unlink(self.csv_path)

    def _write_csv(self,component_kind="customs_duty"):
        fields=[
            "source_version","jurisdiction_country","hs_code","tariff_line_code","description",
            "effective_from","component_code","component_name","component_kind","rate_type",
            "ad_valorem_pct","specific_amount","specific_currency","specific_unit","source_url",
            "data_status","coverage_status",
        ]
        handle=tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",newline="",suffix=".csv",delete=False)
        self.csv_path=handle.name
        writer=csv.DictWriter(handle,fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "source_version":self.version,"jurisdiction_country":"PK","hs_code":self.hs_code,
            "tariff_line_code":self.tariff_line,"description":"Synthetic test tariff line",
            "effective_from":"2026-07-01","component_code":"CD","component_name":"Customs duty",
            "component_kind":component_kind,"rate_type":"ad_valorem","ad_valorem_pct":"5.000000",
            "source_url":"https://fbr.gov.pk/test/tariff.csv","data_status":"official",
            "coverage_status":"base_duty_only",
        })
        handle.close()
        return self.csv_path

    def test_import_creates_reviewed_schedule_and_typed_component_idempotently(self):
        path=self._write_csv(component_kind="")
        output=StringIO()
        call_command("import_tariff_rates",source_code=self.source_code,csv=path,stdout=output)
        self.assertIn("schedules_created=1",output.getvalue())
        self.assertIn("components_created=1",output.getvalue())
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT s.data_status,s.coverage_status,c.component_kind,c.rate_type,c.ad_valorem_pct
                   FROM impex_tariff_schedule s
                   JOIN impex_tariff_component c ON c.tariff_schedule_id=s.id
                   WHERE s.source_registry_id=%s AND s.source_version=%s""",
                [self.source_id,self.version])
            row=cursor.fetchone()
        self.assertEqual(row[0],"official")
        self.assertEqual(row[1],"base_duty_only")
        self.assertEqual(row[2],"customs_duty")
        self.assertEqual(row[3],"ad_valorem")
        self.assertEqual(str(row[4]),"5.000000")
        output=StringIO()
        call_command("import_tariff_rates",source_code=self.source_code,csv=path,stdout=output)
        self.assertIn("schedules_created=0",output.getvalue())
        self.assertIn("components_created=0",output.getvalue())
        self.assertIn("duplicates=1",output.getvalue())

    def test_invalid_component_kind_is_rejected_without_creating_schedule(self):
        path=self._write_csv(component_kind="made_up_tax")
        output=StringIO()
        call_command("import_tariff_rates",source_code=self.source_code,csv=path,stdout=output)
        self.assertIn("rejected=1",output.getvalue())
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM impex_tariff_schedule WHERE source_registry_id=%s AND source_version=%s",
                [self.source_id,self.version])
            self.assertEqual(cursor.fetchone()[0],0)

    def test_unreviewed_source_is_rejected_before_csv_access(self):
        unreviewed_code="test_unreviewed_"+uuid.uuid4().hex[:12]
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_tariff_source_registry
                   (id,code,name,jurisdiction_country,source_url,allowed_domains,data_use_status,is_active)
                   VALUES (%s,%s,'Unreviewed synthetic source','PK','https://fbr.gov.pk/',
                           '[\"fbr.gov.pk\"]'::jsonb,'not_reviewed',true)""",
                [str(uuid.uuid4()),unreviewed_code])
        with self.assertRaises(CommandError):
            call_command("import_tariff_rates",source_code=unreviewed_code,csv="does-not-exist.csv",stdout=StringIO())
