import { requireActiveVerifiedImpexUser } from "./utils"

describe("requireActiveVerifiedImpexUser", () => {
  it("fails closed for an authenticated but unverified IMPEX identity", async () => {
    const updateUsers = jest.fn()
    const req: any = {
      auth_context: { actor_id: "imusr_unverified" },
      scope: {
        resolve: () => ({
          retrieveUser: jest.fn().mockResolvedValue({
            id: "imusr_unverified",
            email: "unverified@example.com",
            email_verified_at: null,
            status: "pending",
          }),
          updateUsers,
        }),
      },
    }

    await expect(requireActiveVerifiedImpexUser(req)).rejects.toMatchObject({
      message: "Email verification is required",
      status: 403,
    })
    expect(updateUsers).not.toHaveBeenCalled()
  })

  it("does not reactivate a suspended identity", async () => {
    const updateUsers = jest.fn()
    const req: any = {
      auth_context: { actor_id: "imusr_suspended" },
      scope: {
        resolve: () => ({
          retrieveUser: jest.fn().mockResolvedValue({
            id: "imusr_suspended",
            email: "suspended@example.com",
            email_verified_at: new Date(),
            status: "suspended",
          }),
          updateUsers,
        }),
      },
    }

    await expect(requireActiveVerifiedImpexUser(req)).rejects.toMatchObject({
      message: "Account is suspended",
      status: 403,
    })
    expect(updateUsers).not.toHaveBeenCalled()
  })
})
