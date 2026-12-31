from __future__ import annotations

import csv
import json
import re
import uuid
from datetime import date
from decimal import Decimal,InvalidOperation
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction


RATE_TYPES={"ad_valorem","specific","compound","exempt","unknown"}
SPECIFIC_UNITS={"kg_gross","100kg_gross","kg_net","100kg_net","piece","litre"}
DATA_STATUSES={"official","non_binding","manual_review"}
COMPONENT_KINDS={"customs_duty","additional_customs_duty","regulatory_duty","excise","import_tax","fee","other"}
REQUIRED={"source_version","jurisdiction_country","hs_code","tariff_line_code","description",
          "effective_from","component_code","component_name","rate_type","source_url","data_status"}
ALLOWED=REQUIRED|{"origin_country","effective_until","ad_valorem_pct","specific_amount",
                  "specific_currency","specific_unit","source_record_id","legal_reference","source_notes",
                  "coverage_status","component_kind"}


def _domain(url):
    try:
        parsed=urlsplit(url)
        if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        host=parsed.hostname.lower().rstrip(".")
        return host[4:] if host.startswith("www.") else host
    except (TypeError,ValueError):
        return None


def _date(value,field,optional=False):
    if optional and not value:
        return None
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError(f"{field} must be an ISO date (YYYY-MM-DD).")
    try:
        parsed=date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} must be a valid calendar date.")
    if parsed.isoformat()!=value:
        raise ValueError(f"{field} must be an ISO date (YYYY-MM-DD).")
    return parsed


def _decimal(value,field,optional=False):
    if optional and not value:
        return None
    try:
        amount=Decimal(value)
        if not amount.is_finite() or amount<0 or amount!=amount.quantize(Decimal("0.000001")):
            raise InvalidOperation
        return amount
    except (InvalidOperation,TypeError,ValueError):
        raise ValueError(f"{field} must be a non-negative decimal with at most 6 decimal places.")


def _iso2(value,field,optional=False):
    if optional and not value:
        return None
    if not re.fullmatch(r"[A-Za-z]{2}",value or ""):
        raise ValueError(f"{field} must be ISO-2.")
    return value.upper()


def _source_allowed(url,domains):
    host=_domain(url)
    if not host:
        return False
    if isinstance(domains,str):
        try:
            decoded=json.loads(domains)
            domains=decoded if isinstance(decoded,list) else [domains]
        except (TypeError,ValueError):
            domains=[domains]
    return any(host==str(d).lower().lstrip(".") or host.endswith("."+str(d).lower().lstrip("."))
               for d in (domains or []))


class Command(BaseCommand):
    help="Import a normalized, source-backed CSV tariff schedule into the versioned reference tables."

    def add_arguments(self,parser):
        parser.add_argument("--source-code",required=True)
        parser.add_argument("--csv",required=True)

    def handle(self,*args,**options):
        source_code=options["source_code"].strip()
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id,code,jurisdiction_country,allowed_domains,data_use_status,is_active
                   FROM impex_tariff_source_registry WHERE code=%s""",[source_code])
            source=cursor.fetchone()
        if not source or not source[5] or source[4] not in {"public_official","attribution_required"}:
            raise CommandError("Tariff source must be active and have reviewed public/attribution permissions.")
        try:
            with open(options["csv"],"r",encoding="utf-8-sig",newline="") as handle:
                reader=csv.DictReader(handle)
                headers=set(reader.fieldnames or [])
                if not REQUIRED.issubset(headers) or not headers.issubset(ALLOWED):
                    raise CommandError("CSV headers do not match the supported normalized tariff format.")
                rows=list(reader)
        except OSError as exc:
            raise CommandError(f"Unable to read tariff CSV: {exc}") from exc
        if len(rows)>20000:
            raise CommandError("Tariff CSV is limited to 20,000 rows.")

        prepared=[]
        errors=[]
        for row_number,row in enumerate(rows,start=2):
            try:
                version=(row.get("source_version") or "").strip()
                jurisdiction=_iso2((row.get("jurisdiction_country") or "").strip(),"jurisdiction_country")
                origin=_iso2((row.get("origin_country") or "").strip(),"origin_country",optional=True)
                hs=(row.get("hs_code") or "").strip()
                tariff_line=(row.get("tariff_line_code") or "").strip()
                if jurisdiction!=source[2].strip():
                    raise ValueError("jurisdiction_country does not match the selected source.")
                if not version or len(version)>60:
                    raise ValueError("source_version is required and must be at most 60 characters.")
                if not re.fullmatch(r"[0-9]{2,10}",hs) or not re.fullmatch(r"[0-9]{2,10}",tariff_line):
                    raise ValueError("hs_code and tariff_line_code must contain 2-10 digits.")
                description=(row.get("description") or "").strip()
                if not description or len(description)>300:
                    raise ValueError("description is required and must be at most 300 characters.")
                effective_from=_date((row.get("effective_from") or "").strip(),"effective_from")
                effective_until=_date((row.get("effective_until") or "").strip(),"effective_until",optional=True)
                if effective_until and effective_until<effective_from:
                    raise ValueError("effective_until cannot be earlier than effective_from.")
                component_code=(row.get("component_code") or "").strip().upper()
                component_name=(row.get("component_name") or "").strip()
                component_kind=(row.get("component_kind") or "customs_duty").strip().lower()
                if component_kind not in COMPONENT_KINDS:
                    raise ValueError("Unsupported component_kind.")
                if not re.fullmatch(r"[A-Z0-9_-]{1,16}",component_code):
                    raise ValueError("component_code must contain 1-16 letters, digits, underscore or hyphen.")
                if not component_name or len(component_name)>120:
                    raise ValueError("component_name is required and must be at most 120 characters.")
                rate_type=(row.get("rate_type") or "").strip().lower()
                if rate_type not in RATE_TYPES:
                    raise ValueError("Unsupported rate_type.")
                ad_valorem=_decimal((row.get("ad_valorem_pct") or "").strip(),"ad_valorem_pct",optional=True)
                specific_amount=_decimal((row.get("specific_amount") or "").strip(),"specific_amount",optional=True)
                currency=(row.get("specific_currency") or "").strip().upper() or None
                unit=(row.get("specific_unit") or "").strip() or None
                if rate_type=="ad_valorem" and (ad_valorem is None or specific_amount is not None or currency or unit):
                    raise ValueError("ad_valorem requires only ad_valorem_pct.")
                if rate_type=="specific" and (ad_valorem is not None or specific_amount is None or not currency or unit not in SPECIFIC_UNITS):
                    raise ValueError("specific requires specific_amount, specific_currency and a supported specific_unit.")
                if rate_type=="compound" and (ad_valorem is None or specific_amount is None or not currency or unit not in SPECIFIC_UNITS):
                    raise ValueError("compound requires ad_valorem_pct and a complete specific rate.")
                if rate_type in {"exempt","unknown"} and (any(x is not None for x in (ad_valorem,specific_amount)) or currency or unit):
                    raise ValueError("exempt and unknown rates cannot contain numeric rate fields.")
                if ad_valorem is not None and ad_valorem>100:
                    raise ValueError("ad_valorem_pct cannot exceed 100.")
                if currency and not re.fullmatch(r"[A-Z]{3}",currency):
                    raise ValueError("specific_currency must be a three-letter code.")
                source_url=(row.get("source_url") or "").strip()
                if not _source_allowed(source_url,source[3]):
                    raise ValueError("source_url must belong to the selected source's approved domain.")
                data_status=(row.get("data_status") or "").strip()
                if data_status not in DATA_STATUSES:
                    raise ValueError("Unsupported data_status.")
                coverage_status=(row.get("coverage_status") or "partial").strip()
                if coverage_status not in {"partial","base_duty_only","complete_duty_components"}:
                    raise ValueError("Unsupported coverage_status.")
                source_record_id=(row.get("source_record_id") or "").strip() or None
                legal_reference=(row.get("legal_reference") or "").strip() or None
                notes=(row.get("source_notes") or "").strip() or None
                if source_record_id and len(source_record_id)>200 or legal_reference and len(legal_reference)>300 or notes and len(notes)>1000:
                    raise ValueError("source_record_id, legal_reference or source_notes is too long.")
                prepared.append({
                    "version":version,"jurisdiction":jurisdiction,"origin":origin,"hs_code":hs,
                    "tariff_line":tariff_line,"description":description,"effective_from":effective_from,
                    "effective_until":effective_until,"component_code":component_code,
                    "component_name":component_name,"component_kind":component_kind,"rate_type":rate_type,"ad_valorem":ad_valorem,
                    "specific_amount":specific_amount,"currency":currency,"unit":unit,
                    "source_url":source_url,"data_status":data_status,"source_record_id":source_record_id,
                    "legal_reference":legal_reference,"notes":notes,"coverage_status":coverage_status,"raw":row
                })
            except (ValueError,TypeError) as exc:
                if len(errors)<100:
                    errors.append({"row":row_number,"error":str(exc)})

        schedules_created=0
        components_created=0
        duplicates=0
        with transaction.atomic():
            with connection.cursor() as cursor:
                for item in prepared:
                    schedule_id=str(uuid.uuid4())
                    cursor.execute(
                        """INSERT INTO impex_tariff_schedule
                           (id,source_registry_id,source_version,source_record_id,jurisdiction_country,
                            origin_country,hs_code,tariff_line_code,description,effective_from,effective_until,
                            source_url,legal_reference,data_status,coverage_status,raw_record)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                           ON CONFLICT DO NOTHING RETURNING id""",
                        [schedule_id,source[0],item["version"],item["source_record_id"],item["jurisdiction"],
                         item["origin"],item["hs_code"],item["tariff_line"],item["description"],
                         item["effective_from"],item["effective_until"],item["source_url"],
                         item["legal_reference"],item["data_status"],item["coverage_status"],json.dumps(item["raw"],sort_keys=True)])
                    inserted=cursor.fetchone()
                    if inserted:
                        schedules_created+=1
                    else:
                        cursor.execute(
                            """SELECT id FROM impex_tariff_schedule WHERE source_registry_id=%s
                               AND source_version=%s AND jurisdiction_country=%s
                               AND COALESCE(origin_country,'')=COALESCE(%s,'')
                               AND tariff_line_code=%s AND effective_from=%s""",
                            [source[0],item["version"],item["jurisdiction"],item["origin"],
                             item["tariff_line"],item["effective_from"]])
                        existing=cursor.fetchone()
                        if not existing:
                            raise CommandError("A tariff schedule uniqueness conflict could not be resolved.")
                        schedule_id=existing[0]
                    component_id=str(uuid.uuid4())
                    cursor.execute(
                        """INSERT INTO impex_tariff_component
                           (id,tariff_schedule_id,component_code,component_name,component_kind,rate_type,
                            ad_valorem_pct,specific_amount,specific_currency,specific_unit,
                            source_notes,calculation_basis)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                           ON CONFLICT DO NOTHING RETURNING id""",
                        [component_id,schedule_id,item["component_code"],item["component_name"],item["component_kind"],
                         item["rate_type"],item["ad_valorem"],item["specific_amount"],item["currency"],
                         item["unit"],item["notes"],json.dumps({"source_version":item["version"],
                         "source_record_id":item["source_record_id"]})])
                    if cursor.fetchone():
                        components_created+=1
                    else:
                        duplicates+=1
        self.stdout.write(self.style.SUCCESS(
            f"Tariff import complete: schedules_created={schedules_created}, "
            f"components_created={components_created}, duplicates={duplicates}, rejected={len(errors)}"
        ))
        for error in errors[:20]:
            self.stdout.write(self.style.WARNING(f"Row {error['row']}: {error['error']}"))
