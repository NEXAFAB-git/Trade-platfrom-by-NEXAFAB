import { SellerRole } from "@mercurjs/types";
import type {
  PermissionDefinition,
  PermissionActor,
} from "@mercurjs/types";

import PermissionsModuleService from "./service";

const catalog: PermissionDefinition[] = [
  { key: "orders", group: "orders", surface: ["admin", "vendor"], rights: ["view", "edit", "manage"] },
  { key: "offers", group: "offers", surface: ["admin", "vendor"], rights: ["view", "edit", "manage"] },
  { key: "inventory_items", group: "inventory", surface: ["admin", "vendor"], rights: ["view", "edit", "manage"] },
  { key: "payouts", group: "payouts", surface: ["admin", "vendor"], rights: ["view", "edit"] },
  { key: "payout_accounts", group: "payouts", surface: ["vendor"], rights: ["view", "edit"], requires: [{ key: "payouts", right: "view" }] },
  { key: "sellers.approval", group: "sellers", surface: ["admin"], rights: ["edit"] },
];

const actor: PermissionActor = {
  actor_type: "member",
  actor_id: "mem_1",
  surface: "vendor",
  seller_id: "sel_1",
  seller_member_id: "selmem_1",
};

const membership = {
  id: "selmem_1",
  seller_id: "sel_1",
  member_id: "mem_1",
  role_id: SellerRole.INVENTORY_MANAGEMENT,
  is_owner: false,
};

describe("PermissionsModuleService", () => {
  it("loads the active seller membership using all identity fields", async () => {
    const listSellerMembers = jest.fn().mockResolvedValue([membership]);
    const service = new PermissionsModuleService({
      seller: { listSellerMembers },
    } as any);

    const permissions = await service.resolvePermissions(actor, catalog);

    expect(listSellerMembers).toHaveBeenCalledWith(
      {
        id: "selmem_1",
        seller_id: "sel_1",
        member_id: "mem_1",
      },
      {
        select: ["id", "seller_id", "member_id", "role_id", "is_owner"],
      },
    );
    expect(permissions.offers).toBe("edit");
    expect(permissions.inventory_items).toBe("edit");
    expect(permissions.payouts).toBeUndefined();
  });

  it("returns no grants when the membership does not exist", async () => {
    const listSellerMembers = jest.fn().mockResolvedValue([]);
    const service = new PermissionsModuleService({
      seller: { listSellerMembers },
    } as any);

    await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
  });

  it("returns no grants when the returned membership identity does not match", async () => {
    const listSellerMembers = jest.fn().mockResolvedValue([
      { ...membership, member_id: "mem_other" },
    ]);
    const service = new PermissionsModuleService({
      seller: { listSellerMembers },
    } as any);

    await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
  });

  it("does not call the seller service when actor context is incomplete", async () => {
    const listSellerMembers = jest.fn();
    const service = new PermissionsModuleService({
      seller: { listSellerMembers },
    } as any);

    await expect(
      service.resolvePermissions({ ...actor, seller_member_id: undefined }, catalog),
    ).resolves.toEqual({});
    expect(listSellerMembers).not.toHaveBeenCalled();
  });

  it("grants admin-surface rights only to explicitly allowlisted actor IDs", async () => {
    const seller = { listSellerMembers: jest.fn() };
    const service = new PermissionsModuleService(
      { seller } as any,
      { options: { admin_actor_ids: ["user_approved"] } } as any,
    );

    await expect(
      service.resolvePermissions(
        { actor_type: "user", actor_id: "user_other", surface: "admin" },
        catalog,
      ),
    ).resolves.toEqual({});

    const permissions = await service.resolvePermissions(
      { actor_type: "user", actor_id: "user_approved", surface: "admin" },
      catalog,
    );

    expect(permissions["sellers.approval"]).toBe("edit");
    expect(permissions.offers).toBe("manage");
    expect(seller.listSellerMembers).not.toHaveBeenCalled();
  });
});
