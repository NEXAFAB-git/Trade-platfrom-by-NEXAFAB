import { Module } from "@medusajs/framework/utils"
import ImpexUserModuleService from "./service"

export const IMPEX_USER_MODULE = "impexUser"

export default Module(IMPEX_USER_MODULE, {
  service: ImpexUserModuleService,
})
