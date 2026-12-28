import {
  createStep,
  createWorkflow,
  StepResponse,
  WorkflowResponse,
} from "@medusajs/framework/workflows-sdk"
import { setAuthAppMetadataStep } from "@medusajs/medusa/core-flows"
import type ImpexUserModuleService from "../modules/impex-user/service"

type Input = {
  email: string
  first_name?: string | null
  last_name?: string | null
  auth_identity_id: string
}

const createImpexUserStep = createStep(
  "create-impex-user",
  async (input: Omit<Input, "auth_identity_id">, { container }) => {
    const users = container.resolve<ImpexUserModuleService>("impexUser")
    const normalizedEmail = input.email.trim().toLowerCase()
    const existing = await users.listUsers({ email: normalizedEmail }, { take: 1 })
    if (existing.length) {
      throw new Error("An IMPEX account already exists for this email")
    }

    const user = await users.createUsers({
      email: normalizedEmail,
      first_name: input.first_name?.trim() || null,
      last_name: input.last_name?.trim() || null,
      status: "pending",
    })

    return new StepResponse(user, user.id)
  },
  async (userId, { container }) => {
    const users = container.resolve<ImpexUserModuleService>("impexUser")
    await users.deleteUsers(userId)
  }
)

const createImpexUserWorkflow = createWorkflow(
  "create-impex-user",
  (input: Input) => {
    const user = createImpexUserStep({
      email: input.email,
      first_name: input.first_name,
      last_name: input.last_name,
    })
    setAuthAppMetadataStep({
      authIdentityId: input.auth_identity_id,
      actorType: "impex_user",
      value: user.id,
    })
    return new WorkflowResponse({ user })
  }
)

export default createImpexUserWorkflow
