import {
  canAcceptBuyerInvitation,
  normalizeInvitationEmail,
} from "./src/modules/buyer-business/invitation-policy";

const now = new Date("2026-12-27T12:00:00.000Z");
const invitation = {
  email: "Buyer@Example.com",
  role: "buyer",
  status: "pending",
  expires_at: "2026-12-28T12:00:00.000Z",
};

describe("IMPEX buyer invitation policy", () => {
  it("normalizes email addresses for matching", () => {
    expect(normalizeInvitationEmail(" Buyer@Example.COM ")).toBe(
      "buyer@example.com",
    );
  });

  it("accepts a pending, unexpired invitation for the verified email", () => {
    expect(
      canAcceptBuyerInvitation(invitation, "buyer@example.com", now),
    ).toBe(true);
  });

  it("rejects a different verified email", () => {
    expect(
      canAcceptBuyerInvitation(invitation, "attacker@example.com", now),
    ).toBe(false);
  });

  it("rejects expired, accepted, or revoked invitations", () => {
    expect(
      canAcceptBuyerInvitation(
        { ...invitation, expires_at: "2026-12-27T11:59:59.000Z" },
        "buyer@example.com",
        now,
      ),
    ).toBe(false);
    expect(
      canAcceptBuyerInvitation(
        { ...invitation, status: "accepted" },
        "buyer@example.com",
        now,
      ),
    ).toBe(false);
    expect(
      canAcceptBuyerInvitation(
        { ...invitation, status: "revoked" },
        "buyer@example.com",
        now,
      ),
    ).toBe(false);
  });

  it("rejects the owner role and unknown roles", () => {
    expect(
      canAcceptBuyerInvitation(
        { ...invitation, role: "owner" },
        "buyer@example.com",
        now,
      ),
    ).toBe(false);
    expect(
      canAcceptBuyerInvitation(
        { ...invitation, role: "platform_admin" },
        "buyer@example.com",
        now,
      ),
    ).toBe(false);
  });
});
