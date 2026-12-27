import { MedusaService } from "@medusajs/framework/utils";

import {
  resolveBuyerAccess,
  type BuyerActorContext,
} from "./access-policy";
import BuyerBusiness from "./models/buyer-business";
import BuyerMembership from "./models/buyer-membership";

class BuyerBusinessModuleService extends MedusaService({
  BuyerBusiness,
  BuyerMembership,
}) {
  async resolveActorPermissions(actor: BuyerActorContext) {
    if (!actor.actor_id || !actor.business_id) {
      return {};
    }

    const memberships = await this.listBuyerMemberships(
      {
        business_id: actor.business_id,
        actor_id: actor.actor_id,
        status: "active",
      },
      { take: 2 },
    );

    // Query the business independently; membership alone must not keep a
    // suspended or deleted business operational.
    const businesses = await this.listBuyerBusinesses(
      { id: actor.business_id },
      { take: 2 },
    );

    return resolveBuyerAccess(actor, memberships, businesses);
  }
}

export default BuyerBusinessModuleService;
