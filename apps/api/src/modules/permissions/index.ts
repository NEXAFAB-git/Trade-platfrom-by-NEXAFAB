import { Module } from "@medusajs/framework/utils";

import PermissionsModuleService from "./service";

export const PERMISSIONS_MODULE = "permissions";

export default Module(PERMISSIONS_MODULE, {
  service: PermissionsModuleService,
});
