export const INVITABLE_BUYER_ROLES = [
  "procurement_manager",
  "buyer",
  "finance",
  "viewer",
] as const;

export type InvitableBuyerRole = (typeof INVITABLE_BUYER_ROLES)[number];

export type BuyerInvitationRecord = {
  email: string;
  role: string;
  status: string;
  expires_at: Date | string;
};

export function normalizeInvitationEmail(email: string): string {
  return email.trim().toLowerCase();
}

export function canAcceptBuyerInvitation(
  invitation: BuyerInvitationRecord,
  verifiedActorEmail: string,
  now: Date = new Date(),
): boolean {
  const expiresAt = new Date(invitation.expires_at);

  return (
    invitation.status === "pending" &&
    Number.isFinite(expiresAt.getTime()) &&
    expiresAt.getTime() > now.getTime() &&
    normalizeInvitationEmail(invitation.email) ===
      normalizeInvitationEmail(verifiedActorEmail) &&
    INVITABLE_BUYER_ROLES.includes(invitation.role as InvitableBuyerRole)
  );
}
