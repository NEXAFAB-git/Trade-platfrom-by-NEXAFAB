import { Module } from "@medusajs/framework/utils";

import BuyerBusinessModuleService from "./service";

export const BUYER_BUSINESS_MODULE = "impexBuyerBusiness";

export default Module(BUYER_BUSINESS_MODULE, {
  service: BuyerBusinessModuleService,
});
