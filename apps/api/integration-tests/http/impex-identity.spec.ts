import { medusaIntegrationTestRunner } from "@medusajs/test-utils"

jest.setTimeout(120_000)

medusaIntegrationTestRunner({
  testSuite: ({ api }) => {
    describe("IMPEX buyer identity HTTP integration", () => {
      const email = `impex-http-${Date.now()}@example.com`
      const password = "IMPEX-Test-Only-Password-42!"
      let registrationToken: string

      it("rejects unauthenticated requests to every protected buyer endpoint", async () => {
        const requests = await Promise.all([
          api.get("/impex/users/me"),
          api.get("/impex/businesses"),
          api.post("/impex/businesses", { name: "No Auth", country_code: "PK" }),
          api.get("/impex/businesses/ibiz_missing/members"),
          api.get("/impex/businesses/ibiz_missing/invitations"),
          api.post("/impex/businesses/ibiz_missing/invitations", {
            email: "member@example.com", role: "buyer",
          }),
          api.delete("/impex/businesses/ibiz_missing/invitations/ibinv_missing"),
          api.post("/impex/invitations/accept", { token: "not-a-real-token" }),
        ])

        for (const response of requests) {
          expect(response.status).toBe(401)
        }
      })

      it("registers EmailPass credentials and returns a registration token", async () => {
        const response = await api.post("/auth/impex_user/emailpass/register", {
          email,
          password,
        })

        expect([200, 201]).toContain(response.status)
        expect(response.data.token).toEqual(expect.any(String))
        registrationToken = response.data.token
      })

      it("does not allow profile association with an email different from the authenticated identity", async () => {
        const response = await api.post("/impex/users", {
          email: "attacker-controlled@example.com",
          first_name: "Spoofed",
        }, {
          headers: { Authorization: `Bearer ${registrationToken}` },
        })

        expect(response.status).toBe(401)
      })

      it("associates the profile to the authenticated EmailPass identity", async () => {
        const response = await api.post("/impex/users", {
          email,
          first_name: "HTTP",
          last_name: "Integration",
        }, {
          headers: { Authorization: `Bearer ${registrationToken}` },
        })

        expect(response.status).toBe(201)
        expect(response.data.user.email).toBe(email)
        expect(response.data.user.status).toBe("pending")
        expect(response.data.user).not.toHaveProperty("password")
        expect(response.data.user).not.toHaveProperty("password_hash")
      })

      it("returns Medusa's verification-required login response before email verification", async () => {
        const response = await api.post("/auth/impex_user/emailpass", {
          email,
          password,
        })

        expect(response.status).toBe(200)
        expect(response.data.verification_required).toBe(true)
        expect(response.data.token).toEqual(expect.any(String))
      })
    })
  },
})
