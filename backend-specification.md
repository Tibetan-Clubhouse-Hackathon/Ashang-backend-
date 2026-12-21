# Backend Specification — Anonymous Adult Connection Platform

**Version:** 0.2 (requirements update) · **API contract:** 0.1.0, unchanged · **Status:** For founder review, not production approval

## 1. Purpose and scope

The web frontend and mobile frontend use one identical backend contract. The backend has not been built. Both developers can use `openapi.yaml` with mock responses now, then switch to the real API without redesigning screens.

The initial product concept is an adult-only connection service where people can discover consenting, discoverable profiles using limited self-reported attributes (age, height, weight) without a public face photo. The expression “roll the dice” refers to uncertainty about appearance, not an actual randomization or gambling feature. No face image, real name, precise location, phone number, or external social handle is returned in an anonymous profile card. Optional user-controlled, verified profile photos are a proposed separate future feature (section 5.1).

Public anonymity means **pseudonymity to other users**, not avoidance of age assurance, moderation, or lawful obligations. Accounts need authenticated access, verified adult status, informed consent, and effective abuse controls. The proposed business model is a paid subscription for men and free access for women, followed by a separate proposed encounter payment; the platform would receive funds and later forward them to the woman after the customer confirms a meeting. The founders additionally propose a voluntary verified-photo program: adult women can choose to upload their own appearance photos, receive an upfront reward from the platform after verification, and customers would pay extra for photo access. This is a founder-proposed model, not an approved implementation. The jurisdiction and legal/payment authorization remain unresolved. This initial non-commercial interface does not implement subscriptions for this business, paid sexual encounters, price lists, offers, reservations, commissions, holding or releasing funds, transfers, or meeting-location arrangements. Commercial functionality and store distribution are subject to separate legal, safety, and policy review before implementation or launch.

## 2. Architecture

```mermaid
flowchart TD
  W[Web frontend] -->|HTTPS JSON| A[Shared REST API v1]
  M[Mobile frontend] -->|HTTPS JSON| A
  I[Authentication and age-assurance provider] --> A
  A --> P[Profile and discovery module]
  A --> C[Mutual connection module]
  A --> S[Trust and safety module]
  A --> U[Account and privacy module]
  P --> D[(PostgreSQL)]
  C --> D
  S --> D
  U --> D
```

Recommended implementation for two developers: modular monolith, one relational database, one deployment initially. The frontend framework and backend language are not prescribed. Spring Boot + PostgreSQL is a reasonable candidate given existing Java experience, but the contract is technology-independent. Authentication and age verification are separate approved providers; never trust a client-supplied `verified` flag. Choose vendors, region and retention settings before production.

## 3. Shared standards

- API root: `/api/v1`; local example: `http://localhost:8080/api/v1`; production HTTPS only, actual hostname TBD.
- JSON UTF-8. Field names camelCase; dates UTC ISO 8601. Height is integer centimeters, weight integer kilograms, age integer completed years. Nullable fields are shown as null in the API, not empty strings.
- Authenticated requests use `Authorization: Bearer <access-token>`; use a standards-based OAuth/OIDC flow with PKCE. For web, use a secure session/BFF pattern or approved token-handling equivalent; do not persist long-lived tokens in browser localStorage. Mobile uses OS secure storage. Auth vendor not selected.
- All IDs are opaque and not sequential. Context-bound discovery tokens expire and are scoped to the viewer. No direct profile lookup by real ID.
- Errors use `{ "code": "ADULT_VERIFICATION_REQUIRED", "message": "Verification required.", "requestId": "req_..." }`. Frontends branch on `code`, not English message text.
- Codes: 400 invalid request, 401 unauthenticated, 403 forbidden/verification required, 404 missing or inaccessible resource, 409 solicited action conflicts with current state, 429 rate limited, 500 server error.
- Cursor pagination, no exact searchable population counts. `nextCursor: null` means no more results; clients must reset upon filter changes.
- Changing the contract requires both developers' review, an updated version and mock fixtures. No client-specific routes unless explicitly approved.

## 4. Account and identity model

An account is created through the identity provider. `GET /me` resolves the authenticated subject internally and returns server-calculated `discoveryEligible` and `canConnect` booleans; clients must treat them as display indicators, not authorization. Users may draft their profiles before verification. An account must be ACTIVE, independently verified as 18+, and satisfy moderation requirements before appearing in discovery or actively connecting.

| State | Meaning |
|---|---|
| PENDING | Not yet eligible for interactive features |
| ACTIVE | Account available; individual feature checks still apply |
| SUSPENDED | Discovery, connections, and messaging disabled |
| DELETION_PENDING | Account hidden; deletion workflow initiated |

Verification states: `NOT_STARTED`, `PENDING`, `VERIFIED_ADULT`, `FAILED`. A failed or expired verification does not enable discovery or connections. The backend accepts only authoritative provider evidence, including verified signed callbacks. Do not retain raw identity documents when a verified adult-status result suffices; vendor and legal review are launch gates. Report suspected minors and coercion immediately to a trained safety team under an appropriate procedure. No underage users in the MVP.

Users do not enter a legal name on the public-facing profile. Public handle is not necessary; a generic card label is enough. An internal, revocable account ID is separate from discovery tokens. No public ranking or appearance scoring.

## 5. Profile and discovery

| Field | Type | Exposure |
|---|---|---|
| ageYears | integer 18+ | Self-reported display age, independent of verified adult status; validate against appropriate age evidence where available |
| heightCm | integer or null | Voluntary self-reported attribute |
| weightKg | integer or null | Voluntary self-reported attribute |
| discoverable | boolean | Owner setting, false by default; only eligible, consented accounts can actually appear |

Age, height and weight are not assurances of appearance or identity. Users can withhold height and weight, edit their data and disable discovery. An unchecked field is never inferred. Exact combinations can aid reidentification in a sparse population: use coarse range filtering, a minimum cohort threshold and bounded results. No public face field or photo upload is present in the existing v0.1 API. Optional photos are now included in the future product requirements below, but require separate consent, image abuse review, privacy design and commercial approval before any implementation.

Discovery returns a bounded page of anonymous cards and short-lived `candidateToken` values. It excludes the requesting account, blocked accounts in either direction, ineligible accounts and accounts already actively connected with the requester. The backend rechecks eligibility at every action. For the current API clients should render a neutral face placeholder only; no dice mechanic, physical attractiveness prediction or fabricated images.

### 5.1 Optional verified profile photos (proposed extension; not in OpenAPI v0.1)

**Founder requirement:** Uploading appearance photos is entirely optional. Users declining photos retain their anonymous profile and ordinary access. A user who chooses to advertise her appearance may submit photos of herself for manual review; the proposed business model rewards approved uploads and makes photo access an additional paid option for customers. No payment or paid-view implementation is specified until the commercial and legal review gates are met.

**Proposed visibility states for future UI:**

| State | Meaning |
|---|---|
| NOT_PROVIDED | No photo submitted; neutral anonymous placeholder remains |
| PENDING_REVIEW | Submitted, accessible only to owner and authorized reviewer; never shown to other users |
| APPROVED_PRIVATE | Review completed; not automatically published |
| APPROVED_SHARED | Owner has separately consented to a defined audience and authorized access; may withdraw consent |
| REJECTED | Not approved; owner may request review or remove submission |
| WITHDRAWN | Future access revoked; deletion/retention procedure applies |

**Trust and privacy requirements:**

- Only independently verified adults can submit their own non-explicit appearance photos; no third-party, stolen, coerced or non-consensual images. A manual review assesses whether the image plausibly belongs to the account owner, using an approved proof method. It cannot guarantee identity or authenticity. Age verification remains independent of photo review.
- The user must explicitly choose whether to submit photos, whether to allow others to view them, and which audience may see them. Verification approval does not constitute permission to publish or sell access. No public raw photo URLs, file metadata, identifying background details or precise location information; private storage, scoped authorization, and logged reviewer access are necessary.
- Consent revocation, reports, blocking, suspension and account deletion revoke future access even where a viewer previously obtained access. Disclose that viewers may still capture screenshots or copies; technical controls cannot promise complete anonymity once an identifying photo is shared.
- The proposed upload reward and extra viewing fee are distinct from encounter payments. Payment does not confer consent to contact, a meeting, or sex. A user must not be pressured to upload pictures or penalized for declining or withdrawing permission. The program needs separate independent review of exploitation and coercion risk, photo rights, commercial eligibility, reward terms, refunds and privacy consequences.
- Open decisions: whether only face portraits or other non-explicit appearance photos are allowed; reviewer workflow, accepted proof of ownership, number of photos, explicit visibility consent, storage and deletion periods, and whether a legally permitted commercial access model can be approved. No paid photo access UI should be activated without that approval.

**Contract impact:** The existing anonymous-card contract remains unchanged. Both frontends can use a placeholder/mock-only display for the optional feature during private product design. The photo storage, moderation, controlled access and commercial interfaces require a separate jointly approved revision of the OpenAPI contract. Do not invent or independently deploy endpoints for these features.

## 6. User flow and connection state machine

1. Sign in, accept service terms and complete adult verification.
2. Create an anonymous profile. Opt in if willing to be discovered; browsing does not automatically make the user discoverable.
3. Browse eligible anonymous profile cards.
4. Submit a connection request using an expiring candidate token. The recipient may accept or decline. Silence is not acceptance.
5. A mutual, eligible acceptance creates one connection. It does not imply consent to a meeting, sexual activity, a transaction or contact outside the service.
6. Both parties may end the connection and report/block at any time. Blocking takes effect on the server immediately and revokes discovery and contact in both directions. No notification should reveal who blocked whom.

| State | Meaning |
|---|---|
| PENDING | Request submitted; only explicit recipient decision can accept |
| ACCEPTED | One connection created atomically |
| DECLINED | No connection or contact |
| EXPIRED | Pending request has expired |
| CLOSED | Previously accepted connection ended; no new contact |

MVP text messaging is restricted to mutually accepted active connections and subject to moderation/abuse controls. No media or external arrangements feature. An authenticated user cannot read another user's contacts, reports or messages. Moderation must protect users from coercion, trafficking, impersonation, harassment, doxxing and commercial solicitation. Consent is reversible at every stage.

## 7. API overview

The companion OpenAPI file is the canonical machine-readable format. The backend MUST enforce all eligibility, ownership, consent and moderation rules independently from client UI.

| Method | Path (relative to /api/v1) | Purpose |
|---|---|---|
| GET | /me | Account/verification state and own profile |
| POST | /me/verification-session | Start adult verification with approved provider |
| PUT | /me/profile | Save own profile and discovery consent |
| DELETE | /me | Request account deletion and immediate deactivation |
| GET | /discovery | Return eligible anonymous profile cards |
| POST | /connection-requests | Request a mutual connection using scoped candidate token |
| GET | /connection-requests | Get own inbound and outbound request summaries |
| POST | /connection-requests/{requestId}/decision | Recipient accepts or declines |
| GET | /connections | List own connections |
| POST | /connections/{connectionId}/close | End connection |
| GET | /connections/{connectionId}/messages | Page of messages belonging to that connection |
| POST | /connections/{connectionId}/messages | Send text to active mutual connection |
| POST | /safety/blocks | Block via authorized interaction context |
| POST | /safety/reports | Report via authorized interaction context |

## 8. Backend data model (conceptual)

| Entity | Important fields and constraints |
|---|---|
| accounts | id, unique identityProviderSubject, status, adultVerifiedAt, createdAt |
| private_verification | accountId, providerReference, status, expiry; access restricted; no raw identity documents by default |
| profiles | accountId unique FK, ageYears, nullable heightCm, nullable weightKg, discoverable, moderationState, updatedAt |
| connection_requests | id, requesterId, recipientId, status, createdAt, expiresAt; unique active direction |
| connections | id, two internal account IDs in canonical order, status, createdAt; unique active pair |
| messages | id, connectionId, senderId, body, createdAt, clientMessageId; unique sender/clientMessageId per connection |
| blocks | blockerId, blockedId, createdAt; unique pair |
| reports | id, reporterId, subjectAccountId, reason, details, status, createdAt; restricted moderator access |
| consent_records | accountId, purpose, termsVersion, timestamp, withdrawnAt |
| audit_events | restricted security/moderation actions, actor, purpose, timestamp; never log auth tokens or message bodies |

Opaque discovery tokens map to internal account IDs in an expiring server-side store or secure signed/encrypted token mechanism; they must never contain a readable account identifier. Profile discovery, acceptance and blocking must be transactionally consistent. Exact data retention periods and deletion exceptions require a documented review rather than indefinite storage.

## 9. Privacy, security, and trust requirements

- Encryption in transit and at rest; access control on every resource; separate restricted verification and moderation data. Never claim full anonymity against the platform or legal processes.
- No exact GPS, face image, exact DOB, identity documents, payment details, phone, email or social account in anonymous public responses. Any future consented image access must follow section 5.1. No sensitive identifiers in push notification payloads. Redact logs, metrics, analytics and error details.
- Protect against enumeration, scraping, token theft, replay, stalking, abusive mass requests and automated accounts. Apply configurable per-account and per-network rate limits, exposure limits and abuse detection with a documented appeal process.
- Server-side schema validation and parameterized database operations. Passwords and tokens are handled by selected provider; no secrets in source code or client bundles.
- Enforce block/close and deleted/suspended account state in the database on read and write, including existing/live connections. Correctly handle duplicate accepts and retries through transactions and idempotent semantics.
- Users may withdraw discoverability, correct information, export data and request deletion through an accessible privacy workflow. No public lookup by name. Define retention/deletion policy and backups before launch.
- Moderation/admin surfaces must be separate, least-privilege, audited, staffed and include risk escalation and response procedures for minor safety and coercion concerns. Do not rely solely on AI moderation. A production launch without safety operations is unacceptable.
- EU operations may involve particularly sensitive information relating to sex life; have privacy counsel assess GDPR lawful basis, Article 9 conditions, need for a DPIA, retention, rights and breach response. Do not treat a generic consent checkbox as sufficient.

## 10. Decision gates (not implemented)

- Define the intended jurisdictions, applicable sexual-services laws, adult age assurance, and independent consenting adult requirements with qualified local counsel and worker-safety expertise. Specify operating model before building commercial features.
- Obtain independent review of the proposed subscription and encounter-payment business model. Accepting customer funds and forwarding them to a third party may trigger payment-services/custody requirements. Do not retain client funds or assume that a normal merchant account permits this activity. Confirm eligibility with an appropriately authorized payment provider. A customer-only confirmation controlling a payout creates a serious dispute and power-imbalance risk; no payment or connection may be treated as consent to sex, and withdrawal of consent must never be penalized. The current API contains no commercial payment, booking, offer, escrow or payout endpoints.
- Review Apple App Store Review Guidelines 1.1.4 and Google Play inappropriate sexual-content/compensated-act policy. A legal activity is not automatically eligible for store distribution. Do not disguise prohibited functionality or evade review.
- Define the actual profile and browsing roles, access rules, price model (if legally and platform-permitted), identity provider, region, minimum cohort size, rate limits, retention windows, abuse staffing and message moderation policy.
- Confirm which choices apply to both frontends. Do not publish or invite real users while these production gates remain incomplete.

References for review (accessed 2026-12-18):
- Apple: https://developer.apple.com/app-store/review/guidelines/ (1.1.4, 1.2)
- Google Play: https://support.google.com/googleplay/android-developer/answer/9878810
- GDPR: https://eur-lex.europa.eu/eli/reg/2016/679/oj (especially Articles 5, 6, 9, 25, 32, 35)
- Austrian FMA: https://www.fma.gv.at/en/financial-service-providers/payment-institutions/ (if Austria is the intended market)
- City of Vienna: https://www.wien.gv.at/zusammenleben/prostitution (if Vienna is the intended market)
- Stripe restricted businesses: https://support.stripe.com/questions/prohibited-and-restricted-businesses-faqs

## 11. Frontend development without a backend

1. Put this Markdown file and `openapi.yaml` in a shared Git repository (one contract; separate app/web repositories are fine).
2. Each developer builds a typed API client against the same schema; use generated or hand-written clients validated against the contract.
3. Use fixtures generated from the OpenAPI examples or an OpenAPI mock server. Use invented adult profiles only. Never load real user data into a mock service or AI prompt.
4. Test loading, success, empty results, expired candidates, 401, verification-required 403, 429, report/block and closed connection states. No fake production auth or adult-verification bypass.
5. Later, replace the mock base URL with a shared staging backend and run contract tests. Agree on a single backend owner and a review process for changes.

Minimum UI screens: sign-in, adult verification/status, profile editor, anonymous discovery, requests, connections, chat, safety controls and account/privacy settings. Both clients must support essential safety and privacy actions. Real-time transport may be added after MVP; polling against the message endpoint is acceptable for prototypes.

## 12. Acceptance criteria

- Web and mobile interpret exactly the same profiles, statuses and API errors.
- Unverified accounts cannot discover or connect; ineligible profiles never appear.
- No identifying data appears on public cards; voluntary attributes can be withheld.
- A request does not create an active connection until independently and explicitly accepted.
- Wrong user, expired token or unauthorized resource access cannot succeed.
- Blocking, closing, suspension and deletion stop prospective contact; retries cannot create duplicate requests/connections/messages.
- Report handling and privacy workflows are testable; no real-user launch before safety, legal, commercial and distribution reviews.

**Open decisions:** Commercial eligibility and payment authorization (including any photo upload rewards and paid photo access); optional-photo review and consent policy; launch jurisdiction; proof-of-age provider; exact profile fields and visibility roles; approval of matching and moderation rules. This draft is not legal advice, production-ready backend code, or a store acceptance guarantee.
