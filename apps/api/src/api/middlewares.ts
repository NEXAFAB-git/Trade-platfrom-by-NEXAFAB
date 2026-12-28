import { authenticate, defineMiddlewares } from "@medusajs/framework/http"

const impexUserAuth = authenticate("impex_user", ["session", "bearer"])

export default defineMiddlewares({
  routes: [
    {
      matcher: "/impex/users",
      method: "POST",
      middlewares: [
        authenticate("impex_user", ["session", "bearer"], {
          allowUnregistered: true,
        }),
      ],
    },
    {
      matcher: "/impex/users/me*",
      middlewares: [impexUserAuth],
    },
    {
      matcher: "/impex/businesses*",
      middlewares: [impexUserAuth],
    },
    {
      matcher: "/impex/invitations/accept",
      method: "POST",
      middlewares: [impexUserAuth],
    },
  ],
})
