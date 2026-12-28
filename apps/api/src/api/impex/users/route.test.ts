import { POST } from "./route"
import createImpexUserWorkflow from "../../../workflows/create-impex-user"

jest.mock("../../../workflows/create-impex-user", () => ({
  __esModule: true,
  default: jest.fn(),
}))

const workflowRun = jest.mocked(createImpexUserWorkflow)

function makeRequest(overrides: Record<string, any> = {}) {
  const graph = jest.fn().mockResolvedValue({
    data: [{
      provider_identities: [{ provider: "emailpass", entity_id: "buyer@example.com" }],
    }],
  })
  const run = jest.fn().mockResolvedValue({ result: { user: { id: "imusr_1" } } })
  workflowRun.mockReturnValue({ run } as any)
  return {
    req: {
      auth_context: { auth_identity_id: "auth_1", actor_id: undefined },
      body: { email: "Buyer@Example.com", first_name: "Buyer", last_name: "One" },
      scope: { resolve: jest.fn(() => ({ graph })) },
      ...overrides,
    } as any,
    graph,
    run,
  }
}

function makeResponse() {
  const res: any = { status: jest.fn(), json: jest.fn() }
  res.status.mockReturnValue(res)
  return res
}

describe("POST /impex/users registration association", () => {
  beforeEach(() => workflowRun.mockReset())

  it("creates a pending User from the authenticated EmailPass identity", async () => {
    const { req, graph, run } = makeRequest()
    const res = makeResponse()

    await POST(req, res)

    expect(graph).toHaveBeenCalledWith(expect.objectContaining({
      entity: "auth_identity",
      filters: { id: "auth_1" },
    }))
    expect(run).toHaveBeenCalledWith({
      input: {
        email: "buyer@example.com",
        first_name: "Buyer",
        last_name: "One",
        auth_identity_id: "auth_1",
      },
    })
    expect(res.status).toHaveBeenCalledWith(201)
    expect(res.json).toHaveBeenCalledWith({ user: { id: "imusr_1" } })
  })

  it("rejects an already-associated identity", async () => {
    const { req } = makeRequest({
      auth_context: { auth_identity_id: "auth_1", actor_id: "imusr_existing" },
    })
    await expect(POST(req, makeResponse())).rejects.toThrow(
      "already associated with an IMPEX User"
    )
  })

  it("rejects a caller-supplied email that differs from the provider identity", async () => {
    const { req, run } = makeRequest()
    req.body.email = "attacker@example.com"

    await expect(POST(req, makeResponse())).rejects.toThrow(
      "does not match the authenticated EmailPass identity"
    )
    expect(run).not.toHaveBeenCalled()
  })

  it("rejects malformed email and missing auth identity before creating a User", async () => {
    const malformed = makeRequest()
    malformed.req.body.email = "not-an-email"
    await expect(POST(malformed.req, makeResponse())).rejects.toThrow("A valid email is required")

    const missingIdentity = makeRequest({
      auth_context: { auth_identity_id: undefined, actor_id: undefined },
    })
    await expect(POST(missingIdentity.req, makeResponse())).rejects.toThrow("A valid email is required")
  })
})
