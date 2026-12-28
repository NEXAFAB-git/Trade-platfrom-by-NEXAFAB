import { sendImpexPasswordReset, sendImpexVerification } from "./impex-auth-email"

const originalFetch = global.fetch
const originalEnv = { ...process.env }

describe("IMPEX authentication email subscribers", () => {
  beforeEach(() => {
    process.env.RESEND_API_KEY = "re_test_key"
    process.env.IMPEX_APP_URL = "https://impex.example.test"
    global.fetch = jest.fn().mockResolvedValue({ ok: true }) as any
  })

  afterEach(() => {
    global.fetch = originalFetch
    process.env = { ...originalEnv }
  })

  it("sends verification only for an associated IMPEX auth identity", async () => {
    const query = { graph: jest.fn().mockResolvedValue({
      data: [{ app_metadata: { impex_user_id: "imusr_1" } }],
    }) }
    await sendImpexVerification({
      event: { data: {
        entity_id: "buyer@example.com",
        entity_type: "email",
        auth_identity_id: "auth_1",
        code: "verify-code",
      } },
      container: { resolve: jest.fn(() => query) },
    } as any)

    expect(global.fetch).toHaveBeenCalledTimes(1)
    const [, request] = (global.fetch as jest.Mock).mock.calls[0]
    const body = JSON.parse(request.body)
    expect(body.to).toEqual(["buyer@example.com"])
    expect(body.from).toBe("IMPEX by NEXAFAB <contact@nexafab.pk>")
    expect(body.html).toContain("https://impex.example.test/verify-email")
    expect(request.headers["Idempotency-Key"]).toContain("impex-auth-")
  })

  it("does not send verification for an identity without an IMPEX User association", async () => {
    const query = { graph: jest.fn().mockResolvedValue({ data: [{ app_metadata: {} }] }) }
    await sendImpexVerification({
      event: { data: {
        entity_id: "other@example.com",
        entity_type: "email",
        auth_identity_id: "auth_other",
        code: "verify-code",
      } },
      container: { resolve: jest.fn(() => query) },
    } as any)

    expect(global.fetch).not.toHaveBeenCalled()
  })

  it("sends password reset only for the impex_user actor", async () => {
    await sendImpexPasswordReset({
      event: { data: {
        entity_id: "buyer@example.com",
        actor_type: "impex_user",
        token: "reset-token",
      } },
    } as any)

    expect(global.fetch).toHaveBeenCalledTimes(1)
    const [, request] = (global.fetch as jest.Mock).mock.calls[0]
    const body = JSON.parse(request.body)
    expect(body.subject).toBe("Reset your IMPEX password")
    expect(body.html).toContain("https://impex.example.test/reset-password")
  })

  it("ignores password reset events for other actor types", async () => {
    await sendImpexPasswordReset({
      event: { data: {
        entity_id: "admin@example.com",
        actor_type: "user",
        token: "reset-token",
      } },
    } as any)

    expect(global.fetch).not.toHaveBeenCalled()
  })

  it("fails closed when the Resend API key is missing", async () => {
    delete process.env.RESEND_API_KEY
    const query = { graph: jest.fn().mockResolvedValue({
      data: [{ app_metadata: { impex_user_id: "imusr_1" } }],
    }) }
    await expect(sendImpexVerification({
      event: { data: {
        entity_id: "buyer@example.com",
        entity_type: "email",
        auth_identity_id: "auth_1",
        code: "verify-code",
      } },
      container: { resolve: jest.fn(() => query) },
    } as any)).rejects.toThrow("Missing RESEND_API_KEY")
  })
})
