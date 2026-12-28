import { createHash, randomBytes } from "node:crypto";
import type { Context } from "@medusajs/framework/types";
import {
  InjectManager,
  InjectTransactionManager,
  MedusaContext,
  MedusaService,
} from "@medusajs/framework/utils";
import type { EntityManager } from "@medusajs/framework/mikro-orm/knex";

import {
  resolveBuyerAccess,
  type BuyerActorContext,
} from "./access-policy";
import {
  canAcceptBuyerInvitation,
  INVITABLE_BUYER_ROLES,
  normalizeInvitationEmail,
  type InvitableBuyerRole,
} from "./invitation-policy";
import BuyerBusiness from "./models/buyer-business";
import BuyerInvitation from "./models/buyer-invitation";
import BuyerMembership from "./models/buyer-membership";

type CreateBusinessWithOwnerInput = {
  name: string;
  legal_name?: string | null;
  country_code: string;
  owner_actor_id: string;
};

type CreateBuyerInvitationInput = {
  business_id: string;
  email: string;
  role: InvitableBuyerRole;
  created_by_actor_id: string;
};

type AcceptBuyerInvitationInput = {
  token: string;
  actor_id: string;
  verified_actor_email: string;
};

class BuyerBusinessModuleService extends MedusaService({
  BuyerBusiness,
  BuyerMembership,
  BuyerInvitation,
}) {
  /**
   * Allocates a monotonically increasing member number per business. The
   * counter row is locked/updated inside the same transaction as membership
   * creation, so concurrent joins cannot receive the same number.
   */
  private async allocateAndCreateMembership_(
    input: {
      business_id: string;
      actor_id: string;
      role: "owner" | InvitableBuyerRole;
      status: "active" | "revoked";
    },
    sharedContext?: Context<EntityManager>,
  ) {
    const manager = sharedContext?.transactionManager;
    if (!manager) {
      throw new Error("A database transaction is required to allocate a member number");
    }

    const rows = await manager.getConnection().execute(
      `INSERT INTO "impex_buyer_member_counter" ("business_id", "last_number")
       VALUES (?, 1)
       ON CONFLICT ("business_id") DO UPDATE
       SET "last_number" = "impex_buyer_member_counter"."last_number" + 1
       RETURNING "last_number"`,
      [input.business_id],
      "all",
      manager.getTransactionContext(),
    ) as Array<{ last_number: number | string }>;

    const allocated = Number(rows?.[0]?.last_number);
    if (!Number.isSafeInteger(allocated) || allocated < 1) {
      throw new Error("Unable to allocate a unique business member number");
    }

    const member_number = `MEM-${String(allocated).padStart(6, "0")}`;
    return this.createBuyerMemberships(
      { ...input, member_number },
      sharedContext,
    );
  }

  /**
   * Creates the buyer business and its first owner membership in one
   * Medusa-managed database transaction. The owner role is assigned here,
   * never accepted from caller input.
   */
  @InjectTransactionManager()
  protected async provisionBusinessWithOwnerTransaction_(
    input: CreateBusinessWithOwnerInput,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    const business = await this.createBuyerBusinesses(
      {
        name: input.name,
        legal_name: input.legal_name ?? null,
        country_code: input.country_code,
        status: "pending",
        created_by_actor_id: input.owner_actor_id,
      },
      sharedContext,
    );

    const ownerMembership = await this.allocateAndCreateMembership_(
      {
        business_id: business.id,
        actor_id: input.owner_actor_id,
        role: "owner",
        status: "active",
      },
      sharedContext,
    );

    return { business, ownerMembership };
  }

  @InjectManager()
  async provisionBusinessWithOwner(
    input: CreateBusinessWithOwnerInput,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    if (
      !input.name?.trim() ||
      !input.country_code?.trim() ||
      !input.owner_actor_id?.trim()
    ) {
      throw new Error("Business name, country code, and owner actor are required");
    }

    return this.provisionBusinessWithOwnerTransaction_(input, sharedContext);
  }

  /**
   * Creates an email-bound invitation. The raw high-entropy token is returned
   * once to a trusted caller for delivery; only its SHA-256 digest is stored.
   * The HTTP/workflow caller must authorize the inviter as a business owner
   * and supply the actor ID from authenticated server context.
   */
  @InjectTransactionManager()
  protected async issueInvitationTransaction_(
    input: CreateBuyerInvitationInput & {
      token_hash: string;
      expires_at: Date;
    },
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    const invitation = await this.createBuyerInvitations(
      {
        business_id: input.business_id,
        email: normalizeInvitationEmail(input.email),
        role: input.role,
        token_hash: input.token_hash,
        status: "pending",
        expires_at: input.expires_at,
        created_by_actor_id: input.created_by_actor_id,
      },
      sharedContext,
    );

    return invitation;
  }

  @InjectManager()
  async issueInvitation(
    input: CreateBuyerInvitationInput,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    if (
      !input.business_id?.trim() ||
      !input.created_by_actor_id?.trim() ||
      !input.email?.trim() ||
      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(input.email.trim()) ||
      !INVITABLE_BUYER_ROLES.includes(input.role)
    ) {
      throw new Error("A valid business, inviter, email, and non-owner role are required");
    }

    const token = randomBytes(32).toString("base64url");
    const token_hash = createHash("sha256").update(token).digest("hex");
    const expires_at = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
    const invitation = await this.issueInvitationTransaction_(
      { ...input, token_hash, expires_at },
      sharedContext,
    );

    return { invitation, token };
  }

  /**
   * Atomically consumes a pending, unexpired invitation and creates the
   * matching membership in the same database transaction. Identity and
   * verified email must come from the authenticated server session.
   */
  @InjectTransactionManager()
  protected async acceptInvitation_(
    input: {
      token_hash: string;
      actor_id: string;
      verified_actor_email: string;
    },
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    const transactionManager = sharedContext?.transactionManager;
    if (!transactionManager) {
      throw new Error("A database transaction is required to accept invitations");
    }

    const invitations = await this.listBuyerInvitations(
      { token_hash: input.token_hash, status: "pending" },
      { take: 2 },
      sharedContext,
    );

    if (invitations.length !== 1) {
      throw new Error("Invitation is invalid, expired, or already used");
    }

    const invitation = invitations[0];
    const now = new Date();

    const invitedBusinesses = await this.listBuyerBusinesses(
      { id: invitation.business_id },
      { take: 2 },
      sharedContext,
    );
    if (invitedBusinesses.length !== 1 || invitedBusinesses[0].status !== "active") {
      throw new Error("Invitation is invalid, expired, or already used");
    }

    if (
      !canAcceptBuyerInvitation(
        invitation,
        input.verified_actor_email,
        now,
      )
    ) {
      throw new Error("Invitation is invalid, expired, or belongs to another email");
    }

    const existingMemberships = await this.listBuyerMemberships(
      {
        business_id: invitation.business_id,
        actor_id: input.actor_id,
        status: "active",
      },
      { take: 2 },
      sharedContext,
    );

    if (existingMemberships.length > 0) {
      throw new Error("This user already has an active business membership");
    }

    // Conditional UPDATE is the single-use gate. Concurrent accept attempts
    // compete on the same pending row; only one can change it to accepted.
    const consumed = await transactionManager.nativeUpdate(
      "impex_buyer_invitation",
      {
        id: invitation.id,
        token_hash: input.token_hash,
        status: "pending",
        expires_at: { $gt: now },
      },
      {
        status: "accepted",
        accepted_by_actor_id: input.actor_id,
        accepted_at: now,
      },
    );

    if (consumed !== 1) {
      throw new Error("Invitation is invalid, expired, or already used");
    }

    // The partial unique DB index is the final race-safe guard if another
    // request creates this membership concurrently. Failure rolls back
    // invitation consumption with the surrounding transaction.
    return this.allocateAndCreateMembership_(
      {
        business_id: invitation.business_id,
        actor_id: input.actor_id,
        role: invitation.role,
        status: "active",
      },
      sharedContext,
    );
  }

  @InjectManager()
  async acceptInvitation(
    input: AcceptBuyerInvitationInput,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    if (
      !input.token?.trim() ||
      !input.actor_id?.trim() ||
      !input.verified_actor_email?.trim()
    ) {
      throw new Error("Invitation token and verified authenticated identity are required");
    }

    const token_hash = createHash("sha256").update(input.token).digest("hex");
    return this.acceptInvitation_(
      {
        token_hash,
        actor_id: input.actor_id,
        verified_actor_email: input.verified_actor_email,
      },
      sharedContext,
    );
  }


  /** Returns active memberships only after the caller has authorized the business. */
  async listBusinessMemberships(business_id: string) {
    return this.listBuyerMemberships(
      { business_id, status: "active" },
      { take: 500 },
    );
  }

  /** Returns safe invitation records scoped to one business. */
  async listBusinessInvitations(business_id: string) {
    const invitations = await this.listBuyerInvitations(
      { business_id },
      { take: 500, order: { created_at: "DESC" } } as any,
    );
    return invitations.map(({ token_hash: _tokenHash, ...safe }) => safe);
  }

  /** Atomic single-use revoke; the business ID is part of the update predicate. */
  @InjectTransactionManager()
  protected async revokeBusinessInvitationTransaction_(
    input: { business_id: string; invitation_id: string },
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    const transactionManager = sharedContext?.transactionManager;
    if (!transactionManager) {
      throw new Error("A database transaction is required to revoke invitations");
    }

    const affected = await transactionManager.nativeUpdate(
      "impex_buyer_invitation",
      {
        id: input.invitation_id,
        business_id: input.business_id,
        status: "pending",
      },
      {
        status: "revoked",
        revoked_at: new Date(),
      },
    );

    if (affected !== 1) {
      throw new Error("Invitation not found");
    }

    return { id: input.invitation_id, business_id: input.business_id, status: "revoked" as const };
  }

  @InjectManager()
  async revokeBusinessInvitation(
    business_id: string,
    invitation_id: string,
    @MedusaContext() sharedContext?: Context<EntityManager>,
  ) {
    if (!business_id?.trim() || !invitation_id?.trim()) {
      throw new Error("Business and invitation IDs are required");
    }
    return this.revokeBusinessInvitationTransaction_(
      { business_id, invitation_id },
      sharedContext,
    );
  }

  async resolveActorPermissions(actor: BuyerActorContext) {
    if (!actor.actor_id || !actor.business_id) {
      return {};
    }

    const memberships = await this.listBuyerMemberships(
      {
        business_id: actor.business_id,
        actor_id: actor.actor_id,
        status: "active",
      },
      { take: 2 },
    );

    // Query the business independently; membership alone must not keep a
    // suspended or deleted business operational.
    const businesses = await this.listBuyerBusinesses(
      { id: actor.business_id },
      { take: 2 },
    );

    return resolveBuyerAccess(actor, memberships, businesses);
  }
}

export default BuyerBusinessModuleService;
