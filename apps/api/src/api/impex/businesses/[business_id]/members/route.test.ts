import { GET } from "./route";
import { requireActiveVerifiedImpexUser } from "../../../utils";

jest.mock("../../../utils", () => ({
  requireActiveVerifiedImpexUser: jest.fn(),
  sendRouteError: jest.fn(),
}));

const requireUser = jest.mocked(requireActiveVerifiedImpexUser);

describe("GET /impex/businesses/:business_id/members", () => {
  beforeEach(() => jest.clearAllMocks());

  it("denies a user without membership-management permission", async () => {
    requireUser.mockResolvedValue({ id: "imusr_other", status: "active" } as any);
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "business:read": true }),
      listBusinessMemberships: jest.fn(),
    };
    const req: any = {
      params: { business_id: "ibiz_target" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await GET(req, res);

    expect(service.resolveActorPermissions).toHaveBeenCalledWith({
      actor_id: "imusr_other",
      business_id: "ibiz_target",
    });
    expect(service.listBusinessMemberships).not.toHaveBeenCalled();
    expect(res.status).toHaveBeenCalledWith(403);
  });

  it("returns business-scoped member numbers only after authorization", async () => {
    requireUser.mockResolvedValue({ id: "imusr_owner", status: "active" } as any);
    const members = [{
      id: "ibmem_1",
      member_number: "MEM-000001",
      business_id: "ibiz_1",
      actor_id: "imusr_owner",
      role: "owner",
      status: "active",
      created_at: new Date("2026-12-28T00:00:00Z"),
    }];
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "members:manage": true }),
      listBusinessMemberships: jest.fn().mockResolvedValue(members),
    };
    const req: any = {
      params: { business_id: "ibiz_1" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { json: jest.fn() };

    await GET(req, res);

    expect(service.listBusinessMemberships).toHaveBeenCalledWith("ibiz_1");
    expect(res.json).toHaveBeenCalledWith({ members });
  });
});
