import { resolveBuyerAccess } from "./access-policy";

const business = { id: "ibiz_a", status: "active" };
const membership = {
  id: "ibmem_a",
  business_id: "ibiz_a",
  actor_id: "imusr_a",
  role: "owner",
  status: "active",
};

describe("business-scoped buyer authorization", () => {
  it("grants owner permissions only for the exact actor/business membership", () => {
    expect(resolveBuyerAccess(
      { actor_id: "imusr_a", business_id: "ibiz_a" },
      [membership],
      [business],
    )["members:manage"]).toBe(true);
  });

  it("denies a valid actor when the requested business ID is different", () => {
    expect(resolveBuyerAccess(
      { actor_id: "imusr_a", business_id: "ibiz_b" },
      [membership],
      [{ id: "ibiz_b", status: "active" }],
    )).toEqual({});
  });

  it("denies suspended and missing businesses even when a membership exists", () => {
    expect(resolveBuyerAccess(
      { actor_id: "imusr_a", business_id: "ibiz_a" },
      [membership],
      [{ id: "ibiz_a", status: "suspended" }],
    )).toEqual({});
    expect(resolveBuyerAccess(
      { actor_id: "imusr_a", business_id: "ibiz_a" },
      [membership],
      [],
    )).toEqual({});
  });

  it("denies ambiguous memberships rather than choosing one", () => {
    expect(resolveBuyerAccess(
      { actor_id: "imusr_a", business_id: "ibiz_a" },
      [membership, membership],
      [business],
    )).toEqual({});
  });

  it("does not grant member-management permission to a viewer", () => {
    expect(resolveBuyerAccess(
      { actor_id: "imusr_a", business_id: "ibiz_a" },
      [{ ...membership, role: "viewer" }],
      [business],
    )["members:manage"]).toBeUndefined();
  });
});
