import { GET, POST } from "./route";
import { requireActiveVerifiedImpexUser } from "../../../utils";
import { sendBuyerInvitationEmail } from "../../../../../modules/buyer-business/invitation-email";

jest.mock("../../../utils", () => ({
  requireActiveVerifiedImpexUser: jest.fn(),
  sendRouteError: jest.fn(),
}));
jest.mock("../../../../../modules/buyer-business/invitation-email", () => ({
  sendBuyerInvitationEmail: jest.fn(),
}));

const requireUser = jest.mocked(requireActiveVerifiedImpexUser);
const sendEmail = jest.mocked(sendBuyerInvitationEmail);

describe("/impex/businesses/:business_id/invitations", () => {
  beforeEach(() => jest.clearAllMocks());

  it("blocks non-owners from creating invitations", async () => {
    requireUser.mockResolvedValue({ id: "imusr_buyer", status: "active" } as any);
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "rfq:create": true }),
      issueInvitation: jest.fn(),
    };
    const req: any = {
      params: { business_id: "ibiz_1" },
      body: { email: "new@example.com", role: "buyer" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await POST(req, res);

    expect(service.issueInvitation).not.toHaveBeenCalled();
    expect(res.status).toHaveBeenCalledWith(403);
  });

  it("sends to the invited email and never returns the raw token or digest", async () => {
    requireUser.mockResolvedValue({ id: "imusr_owner", status: "active" } as any);
    const invitation = {
      id: "ibinv_1",
      business_id: "ibiz_1",
      email: "new@example.com",
      role: "buyer",
      token_hash: "private_digest",
      expires_at: new Date("2027-01-01T00:00:00Z"),
    };
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "members:manage": true }),
      retrieveBuyerBusiness: jest.fn().mockResolvedValue({ id: "ibiz_1", name: "Buyer Co", status: "active" }),
      issueInvitation: jest.fn().mockResolvedValue({ invitation, token: "one-time-secret" }),
      revokeBusinessInvitation: jest.fn(),
    };
    sendEmail.mockResolvedValue({ provider: "resend", provider_message_id: "re_1" });
    const req: any = {
      params: { business_id: "ibiz_1" },
      body: { email: "New@Example.com", role: "buyer", created_by_actor_id: "spoofed" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await POST(req, res);

    expect(service.issueInvitation).toHaveBeenCalledWith({
      business_id: "ibiz_1",
      email: "new@example.com",
      role: "buyer",
      created_by_actor_id: "imusr_owner",
    });
    expect(sendEmail).toHaveBeenCalledWith(expect.objectContaining({
      recipient_email: "new@example.com",
      raw_token: "one-time-secret",
      business_name: "Buyer Co",
    }));
    const response = res.json.mock.calls[0][0];
    expect(JSON.stringify(response)).not.toContain("one-time-secret");
    expect(JSON.stringify(response)).not.toContain("private_digest");
    expect(res.status).toHaveBeenCalledWith(201);
  });

  it("revokes the invitation when the email provider rejects delivery", async () => {
    requireUser.mockResolvedValue({ id: "imusr_owner", status: "active" } as any);
    const invitation = {
      id: "ibinv_2",
      business_id: "ibiz_1",
      email: "new@example.com",
      role: "buyer",
      expires_at: new Date(),
    };
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "members:manage": true }),
      retrieveBuyerBusiness: jest.fn().mockResolvedValue({ name: "Buyer Co", status: "active" }),
      issueInvitation: jest.fn().mockResolvedValue({ invitation, token: "secret" }),
      revokeBusinessInvitation: jest.fn().mockResolvedValue({ id: "ibinv_2" }),
    };
    sendEmail.mockRejectedValue(new Error("provider unavailable"));
    const req: any = {
      params: { business_id: "ibiz_1" },
      body: { email: "new@example.com", role: "buyer" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { status: jest.fn().mockReturnThis(), json: jest.fn() };

    await POST(req, res);

    expect(service.revokeBusinessInvitation).toHaveBeenCalledWith("ibiz_1", "ibinv_2");
    expect(res.status).toHaveBeenCalledWith(502);
  });

  it("lists invitations only for a business owner", async () => {
    requireUser.mockResolvedValue({ id: "imusr_owner", status: "active" } as any);
    const service = {
      resolveActorPermissions: jest.fn().mockResolvedValue({ "members:manage": true }),
      listBusinessInvitations: jest.fn().mockResolvedValue([{ id: "ibinv_1", email: "new@example.com" }]),
    };
    const req: any = {
      params: { business_id: "ibiz_1" },
      scope: { resolve: jest.fn(() => service) },
    };
    const res: any = { json: jest.fn() };

    await GET(req, res);

    expect(service.listBusinessInvitations).toHaveBeenCalledWith("ibiz_1");
    expect(res.json).toHaveBeenCalledWith({ invitations: [{ id: "ibinv_1", email: "new@example.com" }] });
  });
});
