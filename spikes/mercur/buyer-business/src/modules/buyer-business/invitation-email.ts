import type { InvitableBuyerRole } from "./invitation-policy";

type SendBuyerInvitationEmailInput = {
  invitation_id: string;
  recipient_email: string;
  business_name: string;
  role: InvitableBuyerRole;
  raw_token: string;
  expires_at: Date;
};

type ResendEmailResponse = {
  id?: string;
  message?: string;
  name?: string;
};

export type InvitationEmailResult = {
  provider: "resend";
  provider_message_id: string;
};

const FROM_ADDRESS = "IMPEX by NEXAFAB <contact@nexafab.pk>";
const RESEND_ENDPOINT = "https://api.resend.com/emails";

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (character) => {
    const entities: Record<string, string> = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    };
    return entities[character];
  });
}

function invitationRoleLabel(role: InvitableBuyerRole): string {
  const labels: Record<InvitableBuyerRole, string> = {
    procurement_manager: "Procurement Manager",
    buyer: "Buyer",
    finance: "Finance",
    viewer: "Viewer",
  };
  return labels[role];
}

/**
 * Sends one invitation through the IMPEX-owned Resend account.
 *
 * This adapter deliberately accepts the raw token only in memory. Callers
 * must never log the input, token, or generated acceptance URL. The API key
 * is supplied by the deployment environment and is never stored in source.
 */
export async function sendBuyerInvitationEmail(
  input: SendBuyerInvitationEmailInput,
  options: {
    apiKey?: string;
    appBaseUrl?: string;
    fetchImpl?: typeof fetch;
  } = {},
): Promise<InvitationEmailResult> {
  const apiKey = options.apiKey ?? process.env.RESEND_API_KEY;
  const appBaseUrl = (
    options.appBaseUrl ?? process.env.IMPEX_APP_URL ?? ""
  ).replace(/\/$/, "");
  const fetchImpl = options.fetchImpl ?? fetch;

  if (!apiKey) {
    throw new Error("Invitation email is not configured: RESEND_API_KEY is missing");
  }
  if (!appBaseUrl || !/^https:\/\//i.test(appBaseUrl)) {
    throw new Error("Invitation email is not configured: IMPEX_APP_URL must be an HTTPS URL");
  }
  if (!input.invitation_id || !input.recipient_email || !input.raw_token) {
    throw new Error("Invitation email requires an invitation, recipient, and token");
  }

  const acceptUrl = new URL("/buyer/invitations/accept", appBaseUrl);
  acceptUrl.searchParams.set("token", input.raw_token);

  const businessName = escapeHtml(input.business_name);
  const roleLabel = invitationRoleLabel(input.role);
  const expiry = input.expires_at.toUTCString();
  const acceptLink = escapeHtml(acceptUrl.toString());

  const html = [
    "<div style=\"font-family:Arial,sans-serif;max-width:600px;margin:0 auto;color:#172033\">",
    "<h1 style=\"font-size:24px\">You have been invited to join IMPEX</h1>",
    `<p>You have been invited to join <strong>${businessName}</strong> as <strong>${roleLabel}</strong>.</p>`,
    `<p><a href="${acceptLink}" style="display:inline-block;padding:12px 20px;background:#172033;color:#fff;text-decoration:none;border-radius:6px">Accept invitation</a></p>`,
    `<p>This invitation expires on ${escapeHtml(expiry)} and can only be used by the invited email address.</p>`,
    "<p>If you were not expecting this invitation, you can ignore this email.</p>",
    "<p>IMPEX by NEXAFAB</p>",
    "</div>",
  ].join("");

  const text = [
    "You have been invited to join IMPEX.",
    `Business: ${input.business_name}`,
    `Role: ${roleLabel}`,
    `Accept invitation: ${acceptUrl.toString()}`,
    `Expiry: ${expiry}`,
    "The invitation can only be accepted by the invited email address.",
    "If you were not expecting this invitation, ignore this email.",
    "IMPEX by NEXAFAB",
  ].join("\n");

  const response = await fetchImpl(RESEND_ENDPOINT, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
      // A stable key prevents duplicate provider submissions when the same
      // invitation delivery is retried after a network timeout.
      "Idempotency-Key": `impex-buyer-invitation-${input.invitation_id}`,
    },
    body: JSON.stringify({
      from: FROM_ADDRESS,
      to: [input.recipient_email],
      subject: `Invitation to join ${input.business_name} on IMPEX`,
      html,
      text,
    }),
  });

  const payload = (await response.json().catch(() => ({}))) as ResendEmailResponse;
  if (!response.ok || !payload.id) {
    // Do not include request body or token-bearing URL in the thrown error.
    throw new Error(
      `Invitation email provider rejected the request (HTTP ${response.status}): ${payload.message ?? payload.name ?? "unknown provider error"}`,
    );
  }

  return { provider: "resend", provider_message_id: payload.id };
}
