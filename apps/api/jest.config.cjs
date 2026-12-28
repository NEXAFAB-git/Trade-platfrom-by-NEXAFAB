module.exports = {
  testEnvironment: "node",
  testMatch: ["<rootDir>/src/**/*.test.ts"],
  transform: {
    "^.+\\.tsx?$": ["@swc/jest", {
      jsc: {
        parser: { syntax: "typescript", tsx: false },
        target: "es2022",
        transform: { optimizer: { simplify: false } }
      },
      module: { type: "commonjs" }
    }]
  },
  clearMocks: true,
  restoreMocks: true
}
