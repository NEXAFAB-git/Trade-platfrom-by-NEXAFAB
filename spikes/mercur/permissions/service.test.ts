import { SellerRole, SellerStatus } from "@mercurjs/types";
import type {
  PermissionDefinition,
  PermissionActor,
} from "@mercurjs/types";

import PermissionsModuleService from "./service";

const catalog: PermissionDefinition[] = [
  { key: "store", group: "store", surface: ["admin", "vendor"], rights: ["view", "edit"] },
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
    const listSellers = jest.fn().mockResolvedValue([
      { id: "sel_1", status: SellerStatus.OPEN },
    ]);
    const service = new PermissionsModuleService({
      seller: { listSellerMembers, listSellers },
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
    expect(listSellers).toHaveBeenCalledWith(
      { id: "sel_1" },
      { select: ["id", "status"] },
    );
    expect(permissions.offers).toBe("edit");
    expect(permissions.inventory_items).toBe("edit");
    expect(permissions.payouts).toBeUndefined();
  });

  it("returns no grants when the membership does not exist", async () => {
    const listSellerMembers = jest.fn().mockResolvedValue([]);
    const listSellers = jest.fn();
    const service = new PermissionsModuleService({
      seller: { listSellerMembers, listSellers },
    } as any);

    await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
  });

  it("returns no grants when the returned membership identity does not match", async () => {
    const listSellerMembers = jest.fn().mockResolvedValue([
      { ...membership, member_id: "mem_other" },
    ]);
    const listSellers = jest.fn();
    const service = new PermissionsModuleService({
      seller: { listSellerMembers, listSellers },
    } as any);

    await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
  });

  it("does not call the seller service when actor context is incomplete", async () => {
    const listSellerMembers = jest.fn();
    const listSellers = jest.fn();
    const service = new PermissionsModuleService({
      seller: { listSellerMembers, listSellers },
    } as any);

    await expect(
      service.resolvePermissions({ ...actor, seller_member_id: undefined }, catalog),
    ).resolves.toEqual({});
    expect(listSellerMembers).not.toHaveBeenCalled();
  });


  it("limits pending-approval sellers to onboarding actions", async () => {
    const seller = {
      listSellerMembers: jest.fn().mockResolvedValue([
        { ...membership, role_id: SellerRole.SELLER_ADMINISTRATION },
      ]),
      listSellers: jest.fn().mockResolvedValue([
        { id: "sel_1", status: SellerStatus.PENDING_APPROVAL },
      ]),
    };
    const service = new PermissionsModuleService({ seller } as any);

    const permissions = await service.resolvePermissions(
      { ...actor, seller_member_id: "selmem_1" },
      catalog,
    );

    expect(permissions.store).toBe("edit");
    expect(permissions.payouts).toBe("view");
    expect(permissions.payout_accounts).toBe("edit");
    expect(permissions.offers).toBeUndefined();
    expect(permissions.orders).toBeUndefined();
  });

  it("denies operational permissions to suspended sellers", async () => {
    const seller = {
      listSellerMembers: jest.fn().mockResolvedValue([membership]),
      listSellers: jest.fn().mockResolvedValue([
        { id: "sel_1", status: SellerStatus.SUSPENDED },
      ]),
    };
    const service = new PermissionsModuleService({ seller } as any);

    await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
  });

  it("returns no grants when the returned membership belongs to another seller", async () => {
    const seller = {
      listSellerMembers: jest.fn().mockResolvedValue([
        { ...membership, seller_id: "sel_other" },
      ]),
      listSellers: jest.fn(),
    };
    const service = new PermissionsModuleService({ seller } as any);

    await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
    expect(seller.listSellers).not.toHaveBeenCalled();
  });

  it.each([SellerStatus.TERMINATED, "UNKNOWN_STATUS"])(
    "denies operational permissions for seller status %s",
    async (status) => {
      const seller = {
        listSellerMembers: jest.fn().mockResolvedValue([membership]),
        listSellers: jest.fn().mockResolvedValue([
          { id: "sel_1", status },
        ]),
      };
      const service = new PermissionsModuleService({ seller } as any);

      await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
    },
  );

  it("returns no grants when seller lookup is missing or ambiguous", async () => {
    for (const sellers of [
      [],
      [
        { id: "sel_1", status: SellerStatus.OPEN },
        { id: "sel_1", status: SellerStatus.OPEN },
      ],
    ]) {
      const seller = {
        listSellerMembers: jest.fn().mockResolvedValue([membership]),
        listSellers: jest.fn().mockResolvedValue(sellers),
      };
      const service = new PermissionsModuleService({ seller } as any);

      await expect(service.resolvePermissions(actor, catalog)).resolves.toEqual({});
    }
  });

  it("grants admin-surface rights only to explicitly allowlisted actor IDs", async () => {
    const seller = { listSellerMembers: jest.fn(), listSellers: jest.fn() };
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
    expect(seller.listSellers).not.toHaveBeenCalled();
  });
});
