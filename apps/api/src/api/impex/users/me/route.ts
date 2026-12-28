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

  if (!user.email_verified_at) {
    res.status(403).json({ message: "Email verification is required" })
    return
  }

  const activeUser = user.status === "active"
    ? user
    : await users.updateUsers({ id: user.id, status: "active" })

  res.json({ user: activeUser })
}
