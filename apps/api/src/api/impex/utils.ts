import type { AuthenticatedMedusaRequest } from "@medusajs/framework/http";
import type ImpexUserModuleService from "../../modules/impex-user/service";

export async function requireActiveVerifiedImpexUser(
  req: AuthenticatedMedusaRequest,
) {
  const actorId = req.auth_context?.actor_id;
  if (!actorId) {
    const error = new Error("Authentication required");
    (error as any).status = 401;
    throw error;
  }

  const users = req.scope.resolve<ImpexUserModuleService>("impexUser");
  const user = await users.retrieveUser(actorId);

  if (user.status === "suspended") {
    const error = new Error("Account is suspended");
    (error as any).status = 403;
    throw error;
  }

  // These routes are behind Medusa's impex_user authentication middleware,
  // which enforces the configured EmailPass verification requirement.
  // First verified request activates the pending IMPEX profile.
  if (!user.email_verified_at || user.status !== "active") {
    return users.updateUsers({
      id: user.id,
      status: "active",
      email_verified_at: user.email_verified_at ?? new Date(),
    });
  }

  return user;
}

export function sendRouteError(res: any, error: unknown) {
  const status = Number((error as any)?.status) || 500;
  res.status(status).json({
    message: error instanceof Error ? error.message : "Request failed",
  });
}
