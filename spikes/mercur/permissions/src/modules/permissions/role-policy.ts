import { PERMISSION_RIGHT_RANK, SellerRole } from "@mercurjs/types";
import type {
  PermissionDefinition,
  PermissionMap,
  PermissionRight,
  PermissionSurface,
} from "@mercurjs/types";

export const PENDING_SELLER_ONBOARDING_GRANTS: Record<string, PermissionRight> = {
  store: "edit",
  members: "manage",
  "members.invites": "manage",
  payouts: "view",
  payout_accounts: "edit",
  shipping_profiles: "manage",
  shipping_options: "manage",
  fulfillment_sets: "manage",
};

export function restrictToOnboardingGrants(
  roleGrants: Record<string, PermissionRight>,
): Record<string, PermissionRight> {
  const restricted: Record<string, PermissionRight> = {};

  for (const [key, roleRight] of Object.entries(roleGrants)) {
    const onboardingRight = PENDING_SELLER_ONBOARDING_GRANTS[key];
    if (!onboardingRight) {
      continue;
    }

    restricted[key] =
      PERMISSION_RIGHT_RANK[roleRight] <= PERMISSION_RIGHT_RANK[onboardingRight]
        ? roleRight
        : onboardingRight;
  }

  return restricted;
}

export const SELLER_ROLE_GRANTS: Record<string, Record<string, PermissionRight>> = {
  [SellerRole.SELLER_ADMINISTRATION]: {
    store: "edit",
    members: "manage",
    "members.invites": "manage",
    roles: "view",
    products: "manage",
    product_changes: "edit",
    offers: "manage",
    inventory_items: "manage",
    reservations: "manage",
    stock_locations: "view",
    orders: "manage",
    "orders.returns": "manage",
    "orders.edits": "edit",
    "orders.refunds": "edit",
    customers: "view",
    payouts: "view",
    payout_accounts: "edit",
    commission_lines: "view",
    shipping_profiles: "manage",
    shipping_options: "manage",
    fulfillment_sets: "manage",
  },
  [SellerRole.INVENTORY_MANAGEMENT]: {
    products: "view",
    product_changes: "edit",
    offers: "edit",
    inventory_items: "edit",
    reservations: "edit",
    stock_locations: "view",
  },
  [SellerRole.ORDER_MANAGEMENT]: {
    orders: "edit",
    "orders.returns": "edit",
    "orders.edits": "edit",
    "orders.refunds": "view",
    customers: "view",
    inventory_items: "view",
    reservations: "view",
    shipping_profiles: "view",
    shipping_options: "view",
    fulfillment_sets: "edit",
  },
  [SellerRole.ACCOUNTING]: {
    orders: "view",
    payouts: "view",
    payout_accounts: "view",
    commission_lines: "view",
    payments: "view",
  },
  [SellerRole.SUPPORT]: {
    orders: "view",
    "orders.returns": "view",
    customers: "view",
    products: "view",
    offers: "view",
  },
};

export function resolveCatalogPermissions(
  surface: PermissionSurface,
  catalog: PermissionDefinition[],
  grants: Record<string, PermissionRight>,
): PermissionMap {
  const permissions: PermissionMap = {};

  for (const definition of catalog) {
    if (!definition.surface.includes(surface)) {
      continue;
    }

    const right = grants[definition.key];
    if (!right || !definition.rights.includes(right)) {
      continue;
    }

    permissions[definition.key] = right;
  }

  // Enforce catalog prerequisites as well as explicit role grants. Iterate
  // because a prerequisite may itself depend on another permission.
  let changed = true;
  while (changed) {
    changed = false;
    for (const definition of catalog) {
      const granted = permissions[definition.key];
      if (!granted) {
        continue;
      }

      const prerequisitesSatisfied = (definition.requires ?? []).every(
        (requirement) => {
          const prerequisite = permissions[requirement.key];
          return (
            !!prerequisite &&
            PERMISSION_RIGHT_RANK[prerequisite] >=
              PERMISSION_RIGHT_RANK[requirement.right]
          );
        },
      );

      if (!prerequisitesSatisfied) {
        delete permissions[definition.key];
        changed = true;
      }
    }
  }

  return permissions;
}

export function resolveAllSurfacePermissions(
  surface: PermissionSurface,
  catalog: PermissionDefinition[],
): PermissionMap {
  const grants: Record<string, PermissionRight> = {};

  for (const definition of catalog) {
    if (!definition.surface.includes(surface) || !definition.rights.length) {
      continue;
    }

    grants[definition.key] = definition.rights.reduce((highest, right) =>
      PERMISSION_RIGHT_RANK[right] > PERMISSION_RIGHT_RANK[highest]
        ? right
        : highest,
    );
  }

  return resolveCatalogPermissions(surface, catalog, grants);
}
