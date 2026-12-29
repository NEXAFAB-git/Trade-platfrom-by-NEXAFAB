from __future__ import annotations
import json, secrets, uuid
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction, IntegrityError
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from .security import current_session, enforce_rate_limit, hash_secret, normalize_email, RateLimitExceeded
from .authorization import resolve_business_access

ROLES={"procurement_manager","buyer","finance","viewer"}
def body(request):
    if request.content_type!="application/json" or len(request.body)>65536: raise ValueError("A JSON request body is required.")
    try: value=json.loads(request.body or b"{}")
    except (json.JSONDecodeError,UnicodeDecodeError): raise ValueError("Request body must be valid JSON.")
    if not isinstance(value,dict): raise ValueError("JSON body must be an object.")
    return value
def err(message,status): return JsonResponse({"detail":message},status=status)
def limited(exc):
    response=err("Too many attempts. Please try again later.",429); response["Retry-After"]=str(exc.retry_after); return response
def audit(actor,business,action,target,request):
    with connection.cursor() as c:
        c.execute("""INSERT INTO impex_audit_event
          (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
          VALUES (%s,%s,%s,%s,'business_invitation',%s,%s,%s::jsonb)""",
          [str(uuid.uuid4()),actor,business,action,target,request.META.get("REMOTE_ADDR"),
           json.dumps({"user_agent":request.META.get("HTTP_USER_AGENT","")[:500]})])
def queue_email(recipient,business_name,token,ttl):
    if not settings.IMPEX_EMAIL_ENCRYPTION_KEY: raise RuntimeError("Email delivery is not configured.")
    link=f"{settings.IMPEX_PUBLIC_BASE_URL}/accept-invitation?token={token}"
    payload={"subject":f"Invitation to join {business_name} on IMPEX",
      "body":f"You have been invited to join {business_name} on IMPEX.\n\nAccept: {link}\n\nThis single-use invitation expires in {max(1,ttl//3600)} hours. Ignore this email if unexpected."}
    encrypted=Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii")).encrypt(json.dumps(payload).encode())
    with connection.cursor() as c:
        c.execute("INSERT INTO impex_email_outbox (id,recipient,payload_ciphertext) VALUES (%s,%s,%s)",
                  [str(uuid.uuid4()),recipient,encrypted])

@require_POST
def create_invitation(request):
    actor=current_session(request)
    if not actor: return err("Authentication required.",401)
    try:
        enforce_rate_limit("business-invitation-create",request,20,3600)
        data=body(request); business=data.get("business_id")
        if not isinstance(business,str) or not business.strip() or len(business)>128: raise ValueError("A valid business_id is required.")
        email=normalize_email(data.get("email","")); role=data.get("role")
        if not isinstance(role, str) or role not in ROLES: raise ValueError("Invitation role is not allowed.")
        if email==actor["email"]: raise ValueError("You cannot invite your own account.")
        if not settings.IMPEX_EMAIL_ENCRYPTION_KEY: return err("Email delivery is not configured.",503)
        token=secrets.token_urlsafe(32); iid=str(uuid.uuid4()); ttl=settings.BUSINESS_INVITATION_TTL_SECONDS
        with transaction.atomic():
            access, access_status = resolve_business_access(actor, business, "invitations.create", lock=True)
            if access_status == 404: return err("Business not found or access denied.",404)
            if access_status == 403: return err("You do not have permission to invite members.",403)
            with connection.cursor() as c:
                c.execute("""INSERT INTO impex_buyer_invitation
                    (id,business_id,email,role,token_hash,expires_at,created_by_actor_id)
                    VALUES (%s,%s,%s,%s,%s,now()+(%s*interval '1 second'),%s)""",
                    [iid,business,email,role,hash_secret(token),ttl,actor["id"]])
            queue_email(email,access["business_name"],token,ttl); audit(actor["id"],business,"business.invitation_created",iid,request)
        return JsonResponse({"invitation":{"id":iid,"business_id":business,"email":email,"role":role,"status":"pending"},"expires_in":ttl},status=201)
    except RateLimitExceeded as exc: return limited(exc)
    except (ValueError,ValidationError) as exc: return err(str(exc),400)
    except RuntimeError: return err("Email delivery is not configured.",503)

@require_POST
def accept_invitation(request):
    actor=current_session(request)
    if not actor: return err("Authentication required.",401)
    try:
        enforce_rate_limit("business-invitation-accept",request,10,900)
        token=body(request).get("token")
        if not isinstance(token,str) or not token.strip() or len(token)>256: return err("Invitation is invalid, expired, or unavailable.",400)
        with transaction.atomic():
            with connection.cursor() as c:
                c.execute("""SELECT i.id,i.business_id,i.email,i.role,b.status,b.deleted_at
                    FROM impex_buyer_invitation i JOIN impex_buyer_business b ON b.id=i.business_id
                    WHERE i.token_hash=%s AND i.status='pending' AND i.expires_at>now() AND i.deleted_at IS NULL
                    FOR UPDATE OF i""",[hash_secret(token.strip())])
                inv=c.fetchone()
                if not inv: return err("Invitation is invalid, expired, or unavailable.",400)
                iid,business,email,role,bstatus,bdeleted=inv
                if email!=actor["email"] or bstatus=="suspended" or bdeleted is not None:
                    return err("Invitation is invalid, expired, or unavailable.",400)
                c.execute("""SELECT id FROM impex_buyer_business WHERE id=%s AND deleted_at IS NULL
                    AND status<>'suspended' FOR UPDATE""",[business])
                if not c.fetchone(): return err("Invitation is invalid, expired, or unavailable.",400)
                c.execute("""SELECT id FROM impex_buyer_membership WHERE business_id=%s AND actor_id=%s
                    AND status='active' AND deleted_at IS NULL""",[business,actor["id"]])
                if not c.fetchone():
                    c.execute("""INSERT INTO impex_buyer_member_counter (business_id,last_number) VALUES (%s,1)
                        ON CONFLICT (business_id) DO UPDATE SET last_number=impex_buyer_member_counter.last_number+1
                        RETURNING last_number""",[business])
                    number=c.fetchone()[0]
                    c.execute("""INSERT INTO impex_buyer_membership
                        (id,business_id,actor_id,role,status,member_number) VALUES (%s,%s,%s,%s,'active',%s)""",
                        [str(uuid.uuid4()),business,actor["id"],role,f"MEM-{number:06d}"])
                c.execute("""UPDATE impex_buyer_invitation SET status='accepted',accepted_by_actor_id=%s,
                    accepted_at=now(),updated_at=now() WHERE id=%s AND status='pending'""",[actor["id"],iid])
            audit(actor["id"],business,"business.invitation_accepted",iid,request)
        return JsonResponse({"detail":"Business invitation accepted.","business_id":business})
    except RateLimitExceeded as exc: return limited(exc)
    except (ValueError,ValidationError) as exc: return err(str(exc),400)
    except IntegrityError: return err("Invitation could not be accepted. Please refresh and try again.",409)

@require_POST
def revoke_invitation(request):
    actor=current_session(request)
    if not actor: return err("Authentication required.",401)
    try:
        enforce_rate_limit("business-invitation-revoke",request,20,3600)
        iid=body(request).get("invitation_id")
        if not isinstance(iid,str) or not iid.strip() or len(iid)>128: raise ValueError("A valid invitation_id is required.")
        with transaction.atomic():
            with connection.cursor() as c:
                c.execute("""SELECT id,business_id FROM impex_buyer_invitation WHERE id=%s
                    AND status='pending' AND deleted_at IS NULL FOR UPDATE""",[iid])
                row=c.fetchone()
                if not row: return err("Invitation not found or cannot be revoked.",404)
                access, access_status = resolve_business_access(actor, row[1], "invitations.revoke", lock=True)
                if access_status == 404: return err("Invitation not found or cannot be revoked.",404)
                if access_status == 403: return err("You do not have permission to revoke invitations.",403)
                c.execute("""UPDATE impex_buyer_invitation SET status='revoked',revoked_at=now(),updated_at=now()
                    WHERE id=%s AND status='pending'""",[iid])
            audit(actor["id"],row[1],"business.invitation_revoked",iid,request)
        return JsonResponse({"detail":"Invitation revoked."})
    except RateLimitExceeded as exc: return limited(exc)
    except (ValueError,ValidationError) as exc: return err(str(exc),400)
