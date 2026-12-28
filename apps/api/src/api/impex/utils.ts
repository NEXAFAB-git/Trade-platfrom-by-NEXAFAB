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

  // Never infer verification from possession of a bearer token. A token may
  // have been issued during registration; only the verification flow can set
  // email_verified_at. Fail closed if middleware configuration ever drifts.
  if (!user.email_verified_at) {
    const error = new Error("Email verification is required");
    (error as any).status = 403;
    throw error;
  }

  if (user.status !== "active") {
    return users.updateUsers({ id: user.id, status: "active" });
  }

  return user;
}

export function sendRouteError(res: any, error: unknown) {
  const status = Number((error as any)?.status) || 500;
  res.status(status).json({
    message: error instanceof Error ? error.message : "Request failed",
  });
}
