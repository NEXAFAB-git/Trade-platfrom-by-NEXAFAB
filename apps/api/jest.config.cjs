const { loadEnv } = require("@medusajs/framework/utils")
loadEnv("test", process.cwd())

const testType = process.env.TEST_TYPE || "unit"

module.exports = {
  testEnvironment: "node",
  testMatch: testType === "integration:http"
    ? ["<rootDir>/integration-tests/http/*.spec.[jt]s"]
    : ["<rootDir>/src/**/*.test.ts"],
  transform: {
    "^.+\\.tsx?$": ["@swc/jest", {
      jsc: {
        parser: { syntax: "typescript", decorators: true },
        target: "es2022",
        transform: { optimizer: { simplify: false } }
      },
      module: { type: "commonjs" }
    }]
  },
  setupFiles: testType === "integration:http"
    ? ["<rootDir>/integration-tests/setup.js"]
    : [],
  clearMocks: true,
  restoreMocks: true
}
