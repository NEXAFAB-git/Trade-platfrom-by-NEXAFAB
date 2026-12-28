import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http";
import BuyerBusinessModuleService from "../../../../../modules/buyer-business/service";
import { sendBuyerInvitationEmail } from "../../../../../modules/buyer-business/invitation-email";
import type { InvitableBuyerRole } from "../../../../../modules/buyer-business/invitation-policy";
import {
  requireActiveVerifiedImpexUser,
  sendRouteError,
} from "../../../utils";

type CreateInvitationBody = {
  email: string;
  role: InvitableBuyerRole;
};

const ALLOWED_INVITATION_ROLES: readonly string[] = [
  "procurement_manager",
  "buyer",
  "finance",
  "viewer",
];

export async function GET(
  req: AuthenticatedMedusaRequest,
  res: MedusaResponse,
) {
  try {
    const user = await requireActiveVerifiedImpexUser(req);
    const business_id = req.params.business_id;
    const businesses = req.scope.resolve<BuyerBusinessModuleService>("impexBuyerBusiness");
    const permissions = await businesses.resolveActorPermissions({
      actor_id: user.id,
      business_id,
    });

    if (!permissions["members:manage"]) {
      res.status(403).json({ message: "Only this business's owner can manage invitations" });
      return;
    }

    res.json({ invitations: await businesses.listBusinessInvitations(business_id) });
  } catch (error) {
    sendRouteError(res, error);
  }
}

export async function POST(
  req: AuthenticatedMedusaRequest<CreateInvitationBody>,
  res: MedusaResponse,
) {
  try {
    const user = await requireActiveVerifiedImpexUser(req);
    const business_id = req.params.business_id;
    const businesses = req.scope.resolve<BuyerBusinessModuleService>("impexBuyerBusiness");
    const permissions = await businesses.resolveActorPermissions({
      actor_id: user.id,
      business_id,
    });

    if (!permissions["members:manage"]) {
      res.status(403).json({ message: "Only this business's owner can invite members" });
      return;
    }

    const email = req.body?.email?.trim().toLowerCase();
    const role = req.body?.role;
    if (
      !email ||
      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) ||
      typeof role !== "string" ||
      !ALLOWED_INVITATION_ROLES.includes(role)
    ) {
      res.status(400).json({ message: "A valid email and supported non-owner role are required" });
      return;
    }

    const invitationRole = role as InvitableBuyerRole;
    const business = await businesses.retrieveBuyerBusiness(business_id);
    if (business.status !== "active") {
      res.status(409).json({ message: "Business must be active before inviting members" });
      return;
    }

    const { invitation, token } = await businesses.issueInvitation({
      business_id,
      email,
      role: invitationRole,
      created_by_actor_id: user.id,
    });

    try {
      const delivery = await sendBuyerInvitationEmail({
        invitation_id: invitation.id,
        recipient_email: email,
        business_name: business.name,
        role: invitationRole,
        raw_token: token,
        expires_at: new Date(invitation.expires_at),
      });

      const { token_hash: _tokenHash, ...safeInvitation } = invitation;
      res.status(201).json({
        invitation: safeInvitation,
        delivery: {
          provider: delivery.provider,
          provider_message_id: delivery.provider_message_id,
          status: "accepted_by_provider",
        },
      });
    } catch {
      // Do not leave a valid invitation behind when synchronous delivery
      // fails. The raw token is never returned or written to application logs.
      await businesses.revokeBusinessInvitation(business_id, invitation.id);
      res.status(502).json({
        message: "Invitation email could not be submitted; the invitation was revoked",
      });
    }
  } catch (error) {
    sendRouteError(res, error);
  }
}
