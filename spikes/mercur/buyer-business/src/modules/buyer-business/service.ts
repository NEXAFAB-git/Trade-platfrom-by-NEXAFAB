import type { Context } from "@medusajs/framework/types";
import {
  InjectManager,
  InjectTransactionManager,
  MedusaContext,
  MedusaService,
} from "@medusajs/framework/utils";
import type { EntityManager } from "@medusajs/framework/mikro-orm/knex";

import {
  resolveBuyerAccess,
  type BuyerActorContext,
} from "./access-policy";
import BuyerBusiness from "./models/buyer-business";
import BuyerMembership from "./models/buyer-membership";
import BuyerInvitation from "./models/buyer-invitation";

type CreateBusinessWithOwnerInput = {
  name: string;
  legal_name?: string | null;
  country_code: string;
  owner_actor_id: string;
};

class BuyerBusinessModuleService extends MedusaService({
  BuyerBusiness,
  BuyerMembership,
  BuyerInvitation,
}) {
  /**
   * Creates the buyer business and its first owner membership in one
   * Medusa-managed database transaction. The owner role is assigned here,
   * never accepted from caller input.
   */
  @InjectTransactionManager()
  protected async createBusinessWithOwner_(
    input: CreateBusinessWithOwnerInput,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    const business = await this.createBuyerBusinesses(
      {
        name: input.name,
        legal_name: input.legal_name ?? null,
        country_code: input.country_code,
        status: "pending",
        created_by_actor_id: input.owner_actor_id,
      },
      sharedContext,
    );

    const ownerMembership = await this.createBuyerMemberships(
      {
        business_id: business.id,
        actor_id: input.owner_actor_id,
        role: "owner",
        status: "active",
      },
      sharedContext,
    );

    return { business, ownerMembership };
  }

  @InjectManager()
  async createBusinessWithOwner(
    input: CreateBusinessWithOwnerInput,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    if (
      !input.name?.trim() ||
      !input.country_code?.trim() ||
      !input.owner_actor_id?.trim()
    ) {
      throw new Error("Business name, country code, and owner actor are required");
    }

    return this.createBusinessWithOwner_(input, sharedContext);
  }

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
