import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http"
import { MedusaError } from "@medusajs/framework/utils"
import createImpexUserWorkflow from "../../../workflows/create-impex-user"

type RegisterBody = {
  email: string
  first_name?: string
  last_name?: string
}

export async function POST(
  req: AuthenticatedMedusaRequest<RegisterBody>,
  res: MedusaResponse
) {
  // Registration token is authenticated, but must not already belong to an actor.
  if (req.auth_context.actor_id) {
    throw new MedusaError(
      MedusaError.Types.INVALID_DATA,
      "This authentication identity is already associated with an IMPEX User."
    )
  }

  const authIdentityId = req.auth_context.auth_identity_id
  const submittedEmail = req.body?.email?.trim().toLowerCase()
  if (!authIdentityId || !submittedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(submittedEmail)) {
    throw new MedusaError(MedusaError.Types.INVALID_DATA, "A valid email is required.")
  }

  // Derive the address from the authenticated provider identity, never from
  // caller input. This follows Medusa's custom-actor registration contract.
  const query = req.scope.resolve("query")
  const { data: [identity] } = await query.graph({
    entity: "auth_identity",
    fields: ["provider_identities.entity_id", "provider_identities.provider"],
    filters: { id: authIdentityId },
  })

  const providerEmail = identity?.provider_identities?.find(
    (providerIdentity) => providerIdentity?.provider === "emailpass"
  )?.entity_id?.trim().toLowerCase()

  if (!providerEmail || providerEmail !== submittedEmail) {
    throw new MedusaError(
      MedusaError.Types.UNAUTHORIZED,
      "The supplied email does not match the authenticated EmailPass identity."
    )
  }

  const { result } = await createImpexUserWorkflow(req.scope).run({
    input: {
      email: providerEmail,
      first_name: req.body.first_name,
      last_name: req.body.last_name,
      auth_identity_id: authIdentityId,
    },
  })

  res.status(201).json({ user: result.user })
}
