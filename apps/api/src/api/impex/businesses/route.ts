import type { AuthenticatedMedusaRequest, MedusaResponse } from "@medusajs/framework/http";
import BuyerBusinessModuleService from "../../../modules/buyer-business/service";
import {
  requireActiveVerifiedImpexUser,
  sendRouteError,
} from "../utils";

type CreateBusinessBody = {
  name: string;
  legal_name?: string | null;
  country_code: string;
};

export async function POST(
  req: AuthenticatedMedusaRequest<CreateBusinessBody>,
  res: MedusaResponse,
) {
  try {
    const user = await requireActiveVerifiedImpexUser(req);
    const name = req.body?.name?.trim();
    const country_code = req.body?.country_code?.trim().toUpperCase();

    if (!name || !country_code || !/^[A-Z]{2}$/.test(country_code)) {
      res.status(400).json({ message: "Business name and ISO 3166-1 alpha-2 country code are required" });
      return;
    }

    const businesses = req.scope.resolve<BuyerBusinessModuleService>("impexBuyerBusiness");
    const result = await businesses.provisionBusinessWithOwner({
      name,
      legal_name: req.body.legal_name?.trim() || null,
      country_code,
      owner_actor_id: user.id,
    });

    res.status(201).json({
      business: result.business,
      membership: result.ownerMembership,
    });
  } catch (error) {
    sendRouteError(res, error);
  }
}

export async function GET(
  req: AuthenticatedMedusaRequest,
  res: MedusaResponse,
) {
  try {
    const user = await requireActiveVerifiedImpexUser(req);
    const businesses = req.scope.resolve<BuyerBusinessModuleService>("impexBuyerBusiness");
    const memberships = await businesses.listBuyerMemberships(
      { actor_id: user.id, status: "active" },
      { take: 200 },
    );

    const result = await Promise.all(memberships.map(async (membership) => ({
      membership,
      business: await businesses.retrieveBuyerBusiness(membership.business_id),
    })));

    res.json({ businesses: result });
  } catch (error) {
    sendRouteError(res, error);
  }
}
