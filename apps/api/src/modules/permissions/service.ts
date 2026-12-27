import { SellerRole, SellerStatus } from "@mercurjs/types";
import type {
  IPermissionResolver,
  PermissionActor,
  PermissionDefinition,
  PermissionMap,
} from "@mercurjs/types";
import type { InternalModuleDeclaration } from "@medusajs/framework/types";

import {
  resolveAllSurfacePermissions,
  resolveCatalogPermissions,
  SELLER_ROLE_GRANTS,
  restrictToOnboardingGrants,
} from "./role-policy";

type SellerMembership = {
  id: string;
  seller_id: string;
  member_id: string;
  role_id: string | null;
  is_owner: boolean;
};

type SellerMembershipReader = {
  listSellers(
    filters: { id: string },
    config?: { select?: string[] },
  ): Promise<Array<{ id: string; status: string }>>;
  listSellerMembers(
    filters: {
      id: string;
      seller_id: string;
      member_id: string;
    },
    config?: { select?: string[] },
  ): Promise<SellerMembership[]>;
};

type InjectedDependencies = {
  // Medusa injects the main service for the "seller" module because this
  // dependency is declared in the permissions module's config entry.
  seller: SellerMembershipReader;
};

type PermissionsModuleOptions = {
  admin_actor_ids?: string[];
};

class PermissionsModuleService implements IPermissionResolver {
  private readonly seller_: SellerMembershipReader;
  private readonly adminActorIds_: Set<string>;

  constructor(
    { seller }: InjectedDependencies,
    moduleDeclaration?: InternalModuleDeclaration,
  ) {
    this.seller_ = seller;

    const options =
      (moduleDeclaration?.options as PermissionsModuleOptions | undefined) ?? {};
    this.adminActorIds_ = new Set(
      (options.admin_actor_ids ?? []).filter(
        (id): id is string => typeof id === "string" && id.trim().length > 0,
      ),
    );
  }

  async resolvePermissions(
    actor: PermissionActor,
    catalog: PermissionDefinition[],
  ): Promise<PermissionMap> {
    if (!actor?.actor_id) {
      return {};
    }

    if (actor.surface === "admin") {
      // Platform-wide access is explicitly allowlisted by immutable user IDs.
      // An authenticated admin session alone is not sufficient for this grant.
      if (!this.adminActorIds_.has(actor.actor_id)) {
        return {};
      }

      return resolveAllSurfacePermissions("admin", catalog);
    }

    if (
      actor.surface !== "vendor" ||
      actor.actor_type !== "member" ||
      !actor.seller_id ||
      !actor.seller_member_id
    ) {
      return {};
    }

    const memberships = await this.seller_.listSellerMembers(
      {
        id: actor.seller_member_id,
        seller_id: actor.seller_id,
        member_id: actor.actor_id,
      },
      {
        select: ["id", "seller_id", "member_id", "role_id", "is_owner"],
      },
    );

    // Ambiguous or mismatched identity is a denial, never a role fallback.
    if (
      memberships.length !== 1 ||
      memberships[0].id !== actor.seller_member_id ||
      memberships[0].seller_id !== actor.seller_id ||
      memberships[0].member_id !== actor.actor_id
    ) {
      return {};
    }

    const membership = memberships[0];
    if (
      !membership.role_id ||
      !Object.values(SellerRole).includes(membership.role_id as SellerRole)
    ) {
      return {};
    }

    const grants = SELLER_ROLE_GRANTS[membership.role_id];
    if (!grants) {
      return {};
    }

    const sellers = await this.seller_.listSellers(
      { id: actor.seller_id },
      { select: ["id", "status"] },
    );

    if (sellers.length !== 1 || sellers[0].id !== actor.seller_id) {
      return {};
    }

    if (sellers[0].status === SellerStatus.OPEN) {
      return resolveCatalogPermissions("vendor", catalog, grants);
    }

    if (sellers[0].status === SellerStatus.PENDING_APPROVAL) {
      return resolveCatalogPermissions(
        "vendor",
        catalog,
        restrictToOnboardingGrants(grants),
      );
    }

    // Suspended, terminated, and unknown lifecycle states receive no
    // operational permissions. The seller profile/status endpoint remains
    // independently accessible only where Mercur's route explicitly allows it.
    return {};
  }
}

export default PermissionsModuleService;
