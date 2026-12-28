import { SellerRole } from "@mercurjs/types";
import type { PermissionDefinition } from "@mercurjs/types";

import {
  resolveAllSurfacePermissions,
  resolveCatalogPermissions,
  SELLER_ROLE_GRANTS,
} from "./role-policy";

const catalog: PermissionDefinition[] = [
  { key: "orders", group: "orders", surface: ["admin", "vendor"], rights: ["view", "edit", "manage"] },
  { key: "orders.returns", group: "orders", surface: ["admin", "vendor"], rights: ["view", "edit", "manage"], requires: [{ key: "orders", right: "view" }] },
  { key: "offers", group: "offers", surface: ["vendor", "admin"], rights: ["view", "edit", "manage"] },
  { key: "product_changes", group: "products", surface: ["vendor", "admin"], rights: ["view", "edit"] },
  { key: "payouts", group: "payouts", surface: ["vendor", "admin"], rights: ["view", "edit"] },
  { key: "payout_accounts", group: "payouts", surface: ["vendor"], rights: ["view", "edit"], requires: [{ key: "payouts", right: "view" }] },
  { key: "sellers.approval", group: "sellers", surface: ["admin"], rights: ["edit"] },
];

describe("IMPEX Mercur seller role policy", () => {
  it("does not grant admin-only permissions to seller roles", () => {
    const permissions = resolveCatalogPermissions(
      "vendor",
      catalog,
      SELLER_ROLE_GRANTS[SellerRole.SELLER_ADMINISTRATION],
    );

    expect(permissions["sellers.approval"]).toBeUndefined();
  });

  it("grants inventory roles offer and stock access but no payouts", () => {
    const permissions = resolveCatalogPermissions(
      "vendor",
      catalog,
      SELLER_ROLE_GRANTS[SellerRole.INVENTORY_MANAGEMENT],
    );

    expect(permissions.offers).toBe("edit");
    expect(permissions["product_changes"]).toBeUndefined();
    expect(permissions.payouts).toBeUndefined();
    expect(permissions.payout_accounts).toBeUndefined();
  });

  it("denies child permissions when catalog prerequisites are missing", () => {
    const permissions = resolveCatalogPermissions("vendor", catalog, {
      "orders.returns": "edit",
    });

    expect(permissions["orders.returns"]).toBeUndefined();
    expect(permissions.orders).toBeUndefined();
  });

  it("keeps platform admin grants on the admin surface only", () => {
    const permissions = resolveAllSurfacePermissions("admin", catalog);

    expect(permissions["sellers.approval"]).toBe("edit");
    expect(permissions.offers).toBe("manage");
    expect(resolveAllSurfacePermissions("vendor", catalog)["sellers.approval"]).toBeUndefined();
  });
});
