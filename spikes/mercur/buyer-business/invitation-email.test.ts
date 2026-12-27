import { sendBuyerInvitationEmail } from "./src/modules/buyer-business/invitation-email";

describe("IMPEX buyer invitation email adapter", () => {
  const baseInput = {
    invitation_id: "ibinv_test123",
    recipient_email: "buyer@example.com",
    business_name: "Example Imports",
    role: "buyer" as const,
    raw_token: "test-only-secret-token",
    expires_at: new Date("2027-01-03T12:00:00.000Z"),
  };

  it("sends from the NEXAFAB-controlled address and returns provider message ID", async () => {
    let requestUrl = "";
    let requestInit: RequestInit | undefined;
    const fakeFetch: typeof fetch = async (input, init) => {
      requestUrl = String(input);
      requestInit = init;
      return new Response(JSON.stringify({ id: "re_test_message_123" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };

    const result = await sendBuyerInvitationEmail(baseInput, {
      apiKey: "test-api-key",
      appBaseUrl: "https://impex.example",
      fetchImpl: fakeFetch,
    });

    expect(requestUrl).toBe("https://api.resend.com/emails");
    expect(result).toEqual({
      provider: "resend",
      provider_message_id: "re_test_message_123",
    });

    const headers = new Headers(requestInit?.headers);
    expect(headers.get("Authorization")).toBe("Bearer test-api-key");
    expect(headers.get("Idempotency-Key")).toBe(
      "impex-buyer-invitation-ibinv_test123",
    );

    const body = JSON.parse(String(requestInit?.body));
    expect(body.from).toBe("IMPEX by NEXAFAB <contact@nexafab.pk>");
    expect(body.to).toEqual(["buyer@example.com"]);
    expect(body.html).toContain("https://impex.example/buyer/invitations/accept");
    expect(body.text).toContain("Example Imports");
    expect(body.html).not.toContain("test-only-secret-token</");
  });

  it("fails closed when runtime email configuration is missing", async () => {
    await expect(
      sendBuyerInvitationEmail(baseInput, {
        apiKey: "",
        appBaseUrl: "https://impex.example",
        fetchImpl: fetch,
      }),
    ).rejects.toThrow("RESEND_API_KEY is missing");
  });

  it("does not report success when the provider rejects the request", async () => {
    const fakeFetch: typeof fetch = async () =>
      new Response(JSON.stringify({ message: "invalid sender" }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      });

    await expect(
      sendBuyerInvitationEmail(baseInput, {
        apiKey: "test-api-key",
        appBaseUrl: "https://impex.example",
        fetchImpl: fakeFetch,
      }),
    ).rejects.toThrow("HTTP 422");
  });
});
