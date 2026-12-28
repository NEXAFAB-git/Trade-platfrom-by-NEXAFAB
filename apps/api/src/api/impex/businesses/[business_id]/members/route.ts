import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http";
import BuyerBusinessModuleService from "../../../../../modules/buyer-business/service";
import {
  requireActiveVerifiedImpexUser,
  sendRouteError,
} from "../../../utils";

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
      res.status(403).json({ message: "You are not allowed to view this business's member directory" });
      return;
    }

    const members = await businesses.listBusinessMemberships(business_id);
    res.json({
      members: members.map((member) => ({
        id: member.id,
        member_number: member.member_number,
        business_id: member.business_id,
        actor_id: member.actor_id,
        role: member.role,
        status: member.status,
        created_at: member.created_at,
      })),
    });
  } catch (error) {
    sendRouteError(res, error);
  }
}
