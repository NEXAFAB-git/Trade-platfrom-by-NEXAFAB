import { authenticate, defineMiddlewares } from "@medusajs/framework/http"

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
      middlewares: [authenticate("impex_user", ["session", "bearer"])],
    },
  ],
})
