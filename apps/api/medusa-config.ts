const { loadEnv } = require("@medusajs/framework/utils")
const { withMercur } = require("@mercurjs/core")

loadEnv(process.env.NODE_ENV || "development", process.cwd())

const required = ["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "COOKIE_SECRET", "STORE_CORS", "ADMIN_CORS", "VENDOR_CORS", "AUTH_CORS"]
const missing = required.filter((key) => !process.env[key]?.trim())
if (missing.length) {
  throw new Error(`Missing required IMPEX API environment variables: ${missing.join(", ")}`)
}

module.exports = withMercur({
  projectConfig: {
    databaseUrl: process.env.DATABASE_URL,
    redisUrl: process.env.REDIS_URL,
    http: {
      storeCors: process.env.STORE_CORS!,
      adminCors: process.env.ADMIN_CORS!,
      vendorCors: process.env.VENDOR_CORS!,
      authCors: process.env.AUTH_CORS!,
      jwtSecret: process.env.JWT_SECRET!,
      cookieSecret: process.env.COOKIE_SECRET!,
      authMethodsPerActor: {
        user: ["emailpass"],
        impex_user: ["emailpass"],
      },
      authVerificationsPerActor: {
        impex_user: [{ entity_type: "email", auth_provider: "emailpass" }],
      },
      requireActorAssociation: { emailpass: true },
    },
  },
  featureFlags: {
    seller_registration: true,
    rbac: true,
  },
  modules: [
    {
      resolve: "./src/modules/permissions",
      dependencies: ["seller"],
      options: {
        admin_actor_ids: (process.env.IMPEX_ADMIN_ACTOR_IDS ?? "")
          .split(",")
          .map((value) => value.trim())
          .filter(Boolean),
      },
    },
    { resolve: "./src/modules/buyer-business" },
    { resolve: "./src/modules/impex-user" },
    {
      resolve: "@medusajs/medusa/cache-redis",
      options: { redisUrl: process.env.REDIS_URL },
    },
    {
      resolve: "@medusajs/medusa/event-bus-redis",
      options: { redisUrl: process.env.REDIS_URL },
    },
    {
      resolve: "@medusajs/medusa/workflow-engine-redis",
      options: { redis: { url: process.env.REDIS_URL } },
    },
    {
      resolve: "@medusajs/medusa/locking",
      options: {
        providers: [{
          resolve: "@medusajs/medusa/locking-redis",
          id: "locking-redis",
          is_default: true,
          options: { redisUrl: process.env.REDIS_URL },
        }],
      },
    },
    {
      resolve: "@medusajs/medusa/file",
      options: {
        providers: [{
          resolve: "@medusajs/medusa/file-local",
          id: "local",
          options: {
            backend_url: process.env.FILE_BACKEND_URL || "http://localhost:9000/static",
          },
        }],
      },
    },
  ],
})
