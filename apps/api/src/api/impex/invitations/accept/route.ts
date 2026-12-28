import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http";
import BuyerBusinessModuleService from "../../../../modules/buyer-business/service";
import {
  requireActiveVerifiedImpexUser,
  sendRouteError,
} from "../../utils";

type AcceptInvitationBody = { token: string };

export async function POST(
  req: AuthenticatedMedusaRequest<AcceptInvitationBody>,
  res: MedusaResponse,
) {
  let user: Awaited<ReturnType<typeof requireActiveVerifiedImpexUser>>;
  try {
    user = await requireActiveVerifiedImpexUser(req);
  } catch (error) {
    sendRouteError(res, error);
    return;
  }

  const token = req.body?.token?.trim();
  if (!token || token.length > 512 || !user.email || !user.email_verified_at) {
    res.status(400).json({ message: "A valid invitation token and verified IMPEX account are required" });
    return;
  }

  const businesses = req.scope.resolve<BuyerBusinessModuleService>("impexBuyerBusiness");
  try {
    const membership = await businesses.acceptInvitation({
      token,
      actor_id: user.id,
      verified_actor_email: user.email,
    });

    res.status(200).json({
      membership: {
        id: membership.id,
        business_id: membership.business_id,
        member_number: membership.member_number,
        role: membership.role,
        status: membership.status,
      },
    });
  } catch {
    // Deliberately do not reveal whether a token exists, expired, was revoked,
    // or belongs to another email address.
    res.status(400).json({ message: "Invitation is invalid, expired, already used, or not assigned to this account" });
  }
}
