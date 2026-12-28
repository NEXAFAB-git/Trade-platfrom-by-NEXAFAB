import type { SubscriberArgs, SubscriberConfig } from "@medusajs/medusa"
import { sendImpexPasswordReset } from "./impex-auth-email"

export default async function passwordResetEmail(args: SubscriberArgs<{
  entity_id: string
  actor_type: string
  token: string
}>) {
  await sendImpexPasswordReset(args)
}

export const config: SubscriberConfig = {
  event: "auth.password_reset",
}
