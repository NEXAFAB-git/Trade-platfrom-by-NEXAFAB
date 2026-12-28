import { GET, POST } from "./route";
import { requireActiveVerifiedImpexUser } from "../utils";

jest.mock("../utils", () => ({
  requireActiveVerifiedImpexUser: jest.fn(),
  sendRouteError: jest.fn(),
}));

const requireUser = jest.mocked(requireActiveVerifiedImpexUser);

describe("/impex/businesses", () => {
  beforeEach(() => jest.clearAllMocks());

  it("creates a business and owner membership from the authenticated actor, not request input", async () => {
    requireUser.mockResolvedValue({ id: "imusr_verified", email: "owner@example.com", status: "active" } as any);
    const provision = jest.fn().mockResolvedValue({
      business: { id: "ibiz_1", name: "Buyer Co" },
      ownerMembership: { id: "ibmem_1", member_number: "MEM-000001", role: "owner" },
    });
    const req: any = {
      body: { name: "Buyer Co", country_code: "pk", owner_actor_id: "attacker_actor" },
      scope: { resolve: jest.fn(() => ({ provisionBusinessWithOwner: provision })) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await POST(req, res);

    expect(provision).toHaveBeenCalledWith({
      name: "Buyer Co",
      legal_name: null,
      country_code: "PK",
      owner_actor_id: "imusr_verified",
    });
    expect(res.status).toHaveBeenCalledWith(201);
  });

  it("lists only businesses connected to the authenticated actor's memberships", async () => {
    requireUser.mockResolvedValue({ id: "imusr_1", status: "active" } as any);
    const service = {
      listBuyerMemberships: jest.fn().mockResolvedValue([{ business_id: "ibiz_1", actor_id: "imusr_1" }]),
      retrieveBuyerBusiness: jest.fn().mockResolvedValue({ id: "ibiz_1", name: "Buyer Co" }),
    };
    const req: any = { scope: { resolve: jest.fn(() => service) } };
    const res: any = { json: jest.fn() };

    await GET(req, res);

    expect(service.listBuyerMemberships).toHaveBeenCalledWith(
      { actor_id: "imusr_1", status: "active" },
      { take: 200 },
    );
    expect(res.json).toHaveBeenCalledWith({
      businesses: [{ membership: expect.any(Object), business: { id: "ibiz_1", name: "Buyer Co" } }],
    });
  });
});
