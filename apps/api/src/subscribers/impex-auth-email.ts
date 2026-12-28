import { createHash } from "node:crypto"
import type { SubscriberArgs, SubscriberConfig } from "@medusajs/medusa"
import type { MedusaContainer } from "@medusajs/framework/types"

type VerificationPayload = {
  entity_id: string
  entity_type: string
  auth_identity_id: string
  code: string
}
type ResetPayload = { entity_id: string; actor_type: string; token: string }

const required = (key: string) => {
  const value = process.env[key]?.trim()
  if (!value) throw new Error(`Missing ${key} for IMPEX auth email delivery`)
  return value
}
const idempotencyKey = (...parts: string[]) => `impex-auth-${createHash("sha256").update(parts.join(":")).digest("hex")}`
const escapeHtml = (value: string) => value.replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!
)

async function send(to: string, subject: string, link: string, action: string, key: string) {
  const response = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${required("RESEND_API_KEY")}`,
      "Content-Type": "application/json",
      "Idempotency-Key": key,
    },
    body: JSON.stringify({
      from: "IMPEX by NEXAFAB <contact@nexafab.pk>",
      to: [to],
      subject,
      html: `<p>${escapeHtml(action)}</p><p><a href="${escapeHtml(link)}">${escapeHtml(action)}</a></p><p>If you did not request this, ignore this email.</p>`,
      text: `${action}: ${link}\nIf you did not request this, ignore this email.`,
    }),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => ({})) as { message?: string }
    throw new Error(`IMPEX auth email delivery failed (HTTP ${response.status}): ${detail.message ?? "provider error"}`)
  }
}

async function belongsToImpexUser(container: MedusaContainer, id: string) {
  const query = container.resolve("query")
  const { data } = await query.graph({
    entity: "auth_identity",
    fields: ["id", "app_metadata"],
    filters: { id },
  }) as { data: Array<{ app_metadata?: Record<string, unknown> }> }
  return Boolean(data?.[0]?.app_metadata?.impex_user_id)
}

export async function sendImpexVerification({
  event,
  container,
}: SubscriberArgs<VerificationPayload>) {
  const { entity_id: email, entity_type, auth_identity_id, code } = event.data
  if (entity_type !== "email" || !auth_identity_id || !code) return
  if (!(await belongsToImpexUser(container, auth_identity_id))) return
  const url = new URL("/verify-email", required("IMPEX_APP_URL"))
  url.searchParams.set("code", code)
  url.searchParams.set("email", email)
  await send(email, "Verify your IMPEX email address", url.toString(),
    "Verify email", idempotencyKey("verification", auth_identity_id, code))
}

export async function sendImpexPasswordReset({
  event,
}: SubscriberArgs<ResetPayload>) {
  const { entity_id: email, actor_type, token } = event.data
  if (actor_type !== "impex_user" || !token) return
  const url = new URL("/reset-password", required("IMPEX_APP_URL"))
  url.searchParams.set("token", token)
  url.searchParams.set("email", email)
  await send(email, "Reset your IMPEX password", url.toString(),
    "Reset password", idempotencyKey("password-reset", email, token))
}

export default async function verificationEmail(args: SubscriberArgs<VerificationPayload>) {
  await sendImpexVerification(args)
}

export const config: SubscriberConfig = {
  event: "auth.verification_requested",
}
