import { GET } from "./route"

function makeResponse() {
  const res: any = { status: jest.fn(), json: jest.fn() }
  res.status.mockReturnValue(res)
  return res
}

describe("GET /impex/users/me", () => {
  it("returns 401 when no authenticated actor is present", async () => {
    const res = makeResponse()
    await GET({ auth_context: {}, scope: { resolve: jest.fn() } } as any, res)

    expect(res.status).toHaveBeenCalledWith(401)
    expect(res.json).toHaveBeenCalledWith({ message: "Authentication required" })
  })

  it("returns the active profile without mutating it", async () => {
    const user = { id: "imusr_1", status: "active", email_verified_at: new Date() }
    const service = { retrieveUser: jest.fn().mockResolvedValue(user), updateUsers: jest.fn() }
    const req: any = {
      auth_context: { actor_id: "imusr_1" },
      scope: { resolve: jest.fn(() => service) },
    }
    const res = makeResponse()

    await GET(req, res)

    expect(service.retrieveUser).toHaveBeenCalledWith("imusr_1")
    expect(service.updateUsers).not.toHaveBeenCalled()
    expect(res.json).toHaveBeenCalledWith({ user })
  })

  it("never reactivates a suspended account", async () => {
    const service = {
      retrieveUser: jest.fn().mockResolvedValue({ id: "imusr_suspended", status: "suspended" }),
      updateUsers: jest.fn(),
    }
    const req: any = {
      auth_context: { actor_id: "imusr_suspended" },
      scope: { resolve: jest.fn(() => service) },
    }
    const res = makeResponse()

    await GET(req, res)

    expect(service.updateUsers).not.toHaveBeenCalled()
    expect(res.status).toHaveBeenCalledWith(403)
    expect(res.json).toHaveBeenCalledWith({ message: "Account is suspended" })
  })

  it("activates a pending account only after authenticated access", async () => {
    const active = { id: "imusr_pending", status: "active", email_verified_at: expect.any(Date) }
    const service = {
      retrieveUser: jest.fn().mockResolvedValue({
        id: "imusr_pending",
        status: "pending",
        email_verified_at: null,
      }),
      updateUsers: jest.fn().mockResolvedValue(active),
    }
    const req: any = {
      auth_context: { actor_id: "imusr_pending" },
      scope: { resolve: jest.fn(() => service) },
    }
    const res = makeResponse()

    await GET(req, res)

    expect(service.updateUsers).toHaveBeenCalledWith(expect.objectContaining({
      id: "imusr_pending",
      status: "active",
      email_verified_at: expect.any(Date),
    }))
    expect(res.json).toHaveBeenCalledWith({ user: active })
  })
})
