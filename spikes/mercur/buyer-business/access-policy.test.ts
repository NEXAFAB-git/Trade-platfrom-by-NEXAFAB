import {
  resolveBuyerAccess,
  type BuyerActorContext,
  type BuyerBusinessRecord,
  type BuyerMembershipRecord,
} from "./src/modules/buyer-business/access-policy";

const actor: BuyerActorContext = {
  actor_id: "usr_buyer_1",
  business_id: "biz_buyer_1",
};

const membership: BuyerMembershipRecord = {
  id: "bmem_1",
  business_id: "biz_buyer_1",
  actor_id: "usr_buyer_1",
  role: "buyer",
  status: "active",
};

const business: BuyerBusinessRecord = {
  id: "biz_buyer_1",
  status: "active",
};

describe("IMPEX buyer business access policy", () => {
  it("grants only the permissions assigned to a buyer role", () => {
    const permissions = resolveBuyerAccess(actor, [membership], [business]);

    expect(permissions["rfq:create"]).toBe(true);
    expect(permissions["orders:view"]).toBe(true);
    expect(permissions["members:manage"]).toBeUndefined();
    expect(permissions["finance:view"]).toBeUndefined();
  });

  it("denies missing actor or business context", () => {
    expect(
      resolveBuyerAccess({ ...actor, actor_id: undefined }, [membership], [business]),
    ).toEqual({});
    expect(
      resolveBuyerAccess({ ...actor, business_id: undefined }, [membership], [business]),
    ).toEqual({});
  });

  it("denies cross-business membership substitution", () => {
    expect(
      resolveBuyerAccess(actor, [{ ...membership, business_id: "biz_other" }], [business]),
    ).toEqual({});
  });

  it("denies actor substitution", () => {
    expect(
      resolveBuyerAccess(actor, [{ ...membership, actor_id: "usr_other" }], [business]),
    ).toEqual({});
  });

  it("denies revoked or inactive memberships", () => {
    expect(
      resolveBuyerAccess(actor, [{ ...membership, status: "revoked" }], [business]),
    ).toEqual({});
  });

  it("denies missing or ambiguous membership records", () => {
    expect(resolveBuyerAccess(actor, [], [business])).toEqual({});
    expect(resolveBuyerAccess(actor, [membership, membership], [business])).toEqual({});
  });

  it("allows pending business owners onboarding-only access", () => {\n    const permissions = resolveBuyerAccess(actor, [{ ...membership, role: "owner" }], [{ ...business, status: "pending" }]);\n\n    expect(permissions["business:read"]).toBe(true);\n    expect(permissions["business:edit"]).toBe(true);\n    expect(permissions["members:manage"]).toBe(true);\n    expect(permissions["rfq:create"]).toBeUndefined();\n    expect(permissions["orders:view"]).toBeUndefined();\n  });\n\n  it("denies pending business non-owners and suspended or missing businesses", () => {\n    expect(resolveBuyerAccess(actor, [membership], [{ ...business, status: "pending" }])).toEqual({});
    expect(
      resolveBuyerAccess(actor, [membership], [{ ...business, status: "suspended" }]),
    ).toEqual({});
    expect(
      resolveBuyerAccess(actor, [membership], [{ ...business, status: "pending" }]),
    ).toEqual({});
    expect(resolveBuyerAccess(actor, [membership], [])).toEqual({});
  });

  it("denies unknown roles", () => {
    expect(
      resolveBuyerAccess(actor, [{ ...membership, role: "platform_admin" }], [business]),
    ).toEqual({});
  });

  it("does not grant owner permissions to procurement managers", () => {
    const permissions = resolveBuyerAccess(
      actor,
      [{ ...membership, role: "procurement_manager" }],
      [business],
    );

    expect(permissions["rfq:manage"]).toBe(true);
    expect(permissions["members:manage"]).toBeUndefined();
    expect(permissions["business:edit"]).toBeUndefined();
    expect(permissions["finance:view"]).toBeUndefined();
  });

  it("grants finance access without procurement or membership administration", () => {
    const permissions = resolveBuyerAccess(
      actor,
      [{ ...membership, role: "finance" }],
      [business],
    );

    expect(permissions["finance:view"]).toBe(true);
    expect(permissions["orders:view"]).toBe(true);
    expect(permissions["rfq:create"]).toBeUndefined();
    expect(permissions["members:manage"]).toBeUndefined();
  });
});
