import { MedusaService } from "@medusajs/framework/utils"
import User from "./models/user"

class ImpexUserModuleService extends MedusaService({ User }) {}

export default ImpexUserModuleService
