const { MetadataStorage } = require("@medusajs/framework/mikro-orm/core")
const utils = require("@medusajs/framework/utils")

MetadataStorage.clear()

const originalGetConfigFile = utils.getConfigFile
utils.getConfigFile = async (...args) => {
  const result = await originalGetConfigFile(...args)
  if (result.error) {
    console.error("Medusa integration config load detail:", result.error.stack ?? result.error)
  }
  return result
}
