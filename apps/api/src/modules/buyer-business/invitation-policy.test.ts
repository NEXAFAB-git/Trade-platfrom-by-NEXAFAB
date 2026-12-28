import {
  canAcceptBuyerInvitation,
  normalizeInvitationEmail,
} from "./invitation-policy";

describe("buyer invitation acceptance policy", () => {
  const now = new Date("2026-12-28T12:00:00Z");
  const invitation = {
    email: "Buyer@Example.com",
    role: "buyer",
    status: "pending",
    expires_at: new Date("2026-12-29T12:00:00Z"),
  };

  it("normalizes email addresses consistently", () => {
    expect(normalizeInvitationEmail("  Buyer@Example.COM ")).toBe("buyer@example.com");
  });

  it("accepts only the exact normalized invited email while pending and unexpired", () => {
    expect(canAcceptBuyerInvitation(invitation, "buyer@example.com", now)).toBe(true);
    expect(canAcceptBuyerInvitation(invitation, "other@example.com", now)).toBe(false);
  });

  it("rejects expired, accepted, and revoked invitations", () => {
    expect(canAcceptBuyerInvitation({
      ...invitation,
      expires_at: new Date("2026-12-28T11:59:59Z"),
    }, "buyer@example.com", now)).toBe(false);
    expect(canAcceptBuyerInvitation({
      ...invitation,
      status: "accepted",
    }, "buyer@example.com", now)).toBe(false);
    expect(canAcceptBuyerInvitation({
      ...invitation,
      status: "revoked",
    }, "buyer@example.com", now)).toBe(false);
  });

  it("never allows an invitation to grant owner privileges or an unknown role", () => {
    expect(canAcceptBuyerInvitation({
      ...invitation,
      role: "owner",
    }, "buyer@example.com", now)).toBe(false);
    expect(canAcceptBuyerInvitation({
      ...invitation,
      role: "super_admin",
    }, "buyer@example.com", now)).toBe(false);
  });
});
