import { POST } from "./route";
import { requireActiveVerifiedImpexUser } from "../../utils";

jest.mock("../../utils", () => ({
  requireActiveVerifiedImpexUser: jest.fn(),
  sendRouteError: jest.fn(),
}));

const requireUser = jest.mocked(requireActiveVerifiedImpexUser);

describe("POST /impex/invitations/accept", () => {
  beforeEach(() => jest.clearAllMocks());

  it("uses the authenticated verified user's identity and email, never body-supplied identity", async () => {
    requireUser.mockResolvedValue({
      id: "imusr_invitee",
      email: "invitee@example.com",
      email_verified_at: new Date(),
      status: "active",
    } as any);
    const acceptInvitation = jest.fn().mockResolvedValue({
      id: "ibmem_2",
      business_id: "ibiz_1",
      member_number: "MEM-000002",
      role: "buyer",
      status: "active",
    });
    const req: any = {
      body: {
        token: "raw-invitation-token",
        actor_id: "attacker",
        verified_actor_email: "attacker@example.com",
      },
      scope: { resolve: jest.fn(() => ({ acceptInvitation })) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await POST(req, res);

    expect(acceptInvitation).toHaveBeenCalledWith({
      token: "raw-invitation-token",
      actor_id: "imusr_invitee",
      verified_actor_email: "invitee@example.com",
    });
    expect(res.status).toHaveBeenCalledWith(200);
    expect(res.json).toHaveBeenCalledWith({
      membership: {
        id: "ibmem_2",
        business_id: "ibiz_1",
        member_number: "MEM-000002",
        role: "buyer",
        status: "active",
      },
    });
  });

  it("rejects users without a verified email", async () => {
    requireUser.mockResolvedValue({
      id: "imusr_pending",
      email: "invitee@example.com",
      email_verified_at: null,
      status: "pending",
    } as any);
    const acceptInvitation = jest.fn();
    const req: any = {
      body: { token: "token" },
      scope: { resolve: jest.fn(() => ({ acceptInvitation })) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await POST(req, res);

    expect(acceptInvitation).not.toHaveBeenCalled();
    expect(res.status).toHaveBeenCalledWith(400);
  });
});
