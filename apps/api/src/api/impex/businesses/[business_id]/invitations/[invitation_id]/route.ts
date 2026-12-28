import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http";
import BuyerBusinessModuleService from "../../../../../../modules/buyer-business/service";
import {
  requireActiveVerifiedImpexUser,
  sendRouteError,
} from "../../../../utils";

export async function DELETE(
  req: AuthenticatedMedusaRequest,
  res: MedusaResponse,
) {
  try {
    const user = await requireActiveVerifiedImpexUser(req);
    const business_id = req.params.business_id;
    const invitation_id = req.params.invitation_id;
    const businesses = req.scope.resolve<BuyerBusinessModuleService>("impexBuyerBusiness");
    const permissions = await businesses.resolveActorPermissions({
      actor_id: user.id,
      business_id,
    });

    if (!permissions["members:manage"]) {
      res.status(403).json({ message: "Only this business's owner can revoke invitations" });
      return;
    }

    await businesses.revokeBusinessInvitation(business_id, invitation_id);
    res.status(204).send();
  } catch (error) {
    sendRouteError(res, error);
  }
}
