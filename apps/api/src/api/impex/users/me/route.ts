import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http"
import type ImpexUserModuleService from "../../../../modules/impex-user/service"

export async function GET(req: AuthenticatedMedusaRequest, res: MedusaResponse) {
  const actorId = req.auth_context?.actor_id
  if (!actorId) {
    res.status(401).json({ message: "Authentication required" })
    return
  }

  const users = req.scope.resolve<ImpexUserModuleService>("impexUser")
  const user = await users.retrieveUser(actorId)

  if (user.status === "suspended") {
    res.status(403).json({ message: "Account is suspended" })
    return
  }

  // This endpoint is protected by the impex_user actor middleware. Since
  // Medusa rejects unverified actors at authentication, reaching this route
  // is proof that the EmailPass identity has completed required verification.
  const activeUser = user.status === "active"
    ? user
    : await users.updateUsers({
        id: user.id,
        status: "active",
        email_verified_at: user.email_verified_at ?? new Date(),
      })

  res.json({ user: activeUser })
}
