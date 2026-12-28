import { DELETE } from "./route";
import { requireActiveVerifiedImpexUser } from "../../../../utils";

jest.mock("../../../../utils", () => ({
  requireActiveVerifiedImpexUser: jest.fn(),
  sendRouteError: jest.fn(),
}));

const requireUser = jest.mocked(requireActiveVerifiedImpexUser);

describe("DELETE /impex/businesses/:business_id/invitations/:invitation_id", () => {
  beforeEach(() => jest.clearAllMocks());

  it("passes both route IDs to the scoped revoke operation after owner authorization", async () => {
    requireUser.mockResolvedValue({ id: "imusr_owner", status: "active" } as any);
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "members:manage": true }),
      revokeBusinessInvitation: jest.fn().mockResolvedValue({ status: "revoked" }),
    };
    const req: any = {
      params: { business_id: "ibiz_a", invitation_id: "ibinv_b" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), send: jest.fn() };

    await DELETE(req, res);

    expect(service.resolveActorPermissions).toHaveBeenCalledWith({
      actor_id: "imusr_owner",
      business_id: "ibiz_a",
    });
    expect(service.revokeBusinessInvitation).toHaveBeenCalledWith("ibiz_a", "ibinv_b");
    expect(res.status).toHaveBeenCalledWith(204);
  });

  it("does not revoke an invitation for a non-owner", async () => {
    requireUser.mockResolvedValue({ id: "imusr_viewer", status: "active" } as any);
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "business:read": true }),
      revokeBusinessInvitation: jest.fn(),
    };
    const req: any = {
      params: { business_id: "ibiz_a", invitation_id: "ibinv_b" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await DELETE(req, res);

    expect(service.revokeBusinessInvitation).not.toHaveBeenCalled();
    expect(res.status).toHaveBeenCalledWith(403);
  });
});
