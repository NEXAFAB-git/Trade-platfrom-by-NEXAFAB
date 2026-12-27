import { Module } from "@medusajs/framework/utils";

import BuyerBusinessModuleService from "./service";

export const BUYER_BUSINESS_MODULE = "impexBuyerBusiness";

// Kept as a provider adapter so the invitation workflow does not depend on
// Resend-specific request details.
export { sendBuyerInvitationEmail } from "./invitation-email";

export default Module(BUYER_BUSINESS_MODULE, {
  service: BuyerBusinessModuleService,
});
