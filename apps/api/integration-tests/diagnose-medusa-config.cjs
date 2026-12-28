const { loadEnv, getConfigFile } = require("@medusajs/framework/utils")

loadEnv("test", process.cwd())

async function main() {
  const result = await getConfigFile(process.cwd(), "medusa-config")
  if (result.error) {
    console.error("[medusa-config diagnostic] Original config-loading error:")
    console.error(result.error.stack || result.error)
    if (result.error.cause) {
      console.error("[medusa-config diagnostic] Cause:")
      console.error(result.error.cause.stack || result.error.cause)
    }
    process.exitCode = 0
    return
  }
  console.log("[medusa-config diagnostic] Config loaded successfully")
}

main().catch((error) => {
  console.error("[medusa-config diagnostic] Diagnostic itself failed:")
  console.error(error.stack || error)
  process.exitCode = 0
})
