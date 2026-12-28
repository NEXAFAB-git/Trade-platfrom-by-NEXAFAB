export const BUYER_ROLES = [
  "owner",
  "procurement_manager",
  "buyer",
  "finance",
  "viewer",
] as const;

export type BuyerRole = (typeof BUYER_ROLES)[number];

export type BuyerMembershipRecord = {
  id: string;
  business_id: string;
  actor_id: string;
  role: string;
  status: string;
};

export type BuyerBusinessRecord = {
  id: string;
  status: string;
};

export type BuyerActorContext = {
  actor_id?: string | null;
  business_id?: string | null;
};

export type BuyerPermissionMap = Record<string, true>;

const ROLE_PERMISSIONS: Record<BuyerRole, readonly string[]> = {
  owner: [
    "business:read",
    "business:edit",
    "members:manage",
    "rfq:create",
    "rfq:manage",
    "quotes:view",
    "orders:view",
    "orders:manage",
    "shipments:view",
    "finance:view",
  ],
  procurement_manager: [
    "business:read",
    "rfq:create",
    "rfq:manage",
    "quotes:view",
    "orders:view",
    "shipments:view",
  ],
  buyer: [
    "business:read",
    "rfq:create",
    "quotes:view",
    "orders:view",
    "shipments:view",
  ],
  finance: [
    "business:read",
    "orders:view",
    "finance:view",
  ],
  viewer: [
    "business:read",
    "quotes:view",
    "orders:view",
    "shipments:view",
  ],
};

export function resolveBuyerAccess(
  actor: BuyerActorContext,
  memberships: BuyerMembershipRecord[],
  businesses: BuyerBusinessRecord[],
): BuyerPermissionMap {
  if (!actor.actor_id || !actor.business_id) {
    return {};
  }

  // Exact tuple matching and exactly one active membership are required.
  // Ambiguous, revoked, or mismatched records deny access.
  if (
    memberships.length !== 1 ||
    memberships[0].business_id !== actor.business_id ||
    memberships[0].actor_id !== actor.actor_id ||
    memberships[0].status !== "active"
  ) {
    return {};
  }

  if (
    businesses.length !== 1 ||
    businesses[0].id !== actor.business_id
  ) {
    return {};
  }

  const role = memberships[0].role as BuyerRole;
  if (!BUYER_ROLES.includes(role)) {
    return {};
  }

  // Newly registered businesses remain pending until reviewed. Their owner
  // can complete basic onboarding, but cannot transact before activation.
  if (businesses[0].status === "pending") {
    if (role !== "owner") {
      return {};
    }

    return {
      "business:read": true,
      "business:edit": true,
      "members:manage": true,
    };
  }

  if (businesses[0].status !== "active") {
    return {};
  }

  return Object.fromEntries(
    ROLE_PERMISSIONS[role].map((permission) => [permission, true]),
  );
}
