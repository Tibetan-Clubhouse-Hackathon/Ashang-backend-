import hashlib
import secrets
from datetime import timedelta
from io import StringIO
from urllib.parse import urlencode

from django.core.management import call_command
from django.conf import settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import ConsentRecord, User, VerificationRecord
from profiles.models import CandidateToken, Profile
from safety.models import Block


def create_eligible_account(index, discoverable=True):
    user = User.objects.create_user(
        username=f"eligible-{index}",
        email=f"eligible-{index}@example.test",
        password="a-strong-password",
        status=User.Status.ACTIVE,
        adult_verification_status=User.AdultVerificationStatus.VERIFIED_ADULT,
        adult_verified_at=timezone.now(),
    )
    VerificationRecord.objects.create(
        account=user,
        provider_name="approved-test-provider",
        provider_reference=f"test-verification-{index}",
        status=VerificationRecord.Status.VERIFIED_ADULT,
        expires_at=timezone.now() + timedelta(days=30),
    )
    ConsentRecord.objects.create(
        account=user,
        purpose=ConsentRecord.Purpose.TERMS,
        terms_version=settings.TERMS_VERSION,
        accepted_at=timezone.now(),
    )
    Profile.objects.create(
        account=user,
        age_years=25 + index if isinstance(index, int) else 25,
        height_cm=None,
        weight_kg=None,
        discoverable=discoverable,
        moderation_state=Profile.ModerationState.APPROVED,
    )
    if discoverable:
        ConsentRecord.objects.create(
            account=user,
            purpose=ConsentRecord.Purpose.DISCOVERY,
            terms_version=settings.TERMS_VERSION,
            accepted_at=timezone.now(),
        )
    return user


class DiscoveryApiTests(APITestCase):
    def setUp(self):
        self.viewer = create_eligible_account("viewer", discoverable=False)
        self.client.force_authenticate(self.viewer)

    def test_discovery_obeys_minimum_cohort_and_hides_internal_identifiers(self):
        candidates = [create_eligible_account(index) for index in range(6)]
        Block.objects.create(blocker=self.viewer, blocked=candidates[0])

        response = self.client.get("/api/v1/discovery")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertIsNone(response.data["nextCursor"])
        self.assertNotIn(25, [card["ageYears"] for card in response.data["results"]])
        for card in response.data["results"]:
            self.assertEqual(set(card), {
                "ageYears", "heightCm", "weightKg", "candidateToken", "candidateTokenExpiresAt"
            })
            self.assertNotIn("email", card)
            self.assertNotIn("accountId", card)
            self.assertNotIn("facePhoto", card)
            self.assertNotEqual(card["candidateToken"], str(candidates[1].pk))

    def test_unverified_viewer_cannot_discover(self):
        self.viewer.adult_verification_status = User.AdultVerificationStatus.PENDING
        self.viewer.adult_verified_at = None
        self.viewer.save(update_fields=("adult_verification_status", "adult_verified_at"))
        Profile.objects.filter(account=self.viewer).update(
            moderation_state=Profile.ModerationState.APPROVED
        )
        create_eligible_account("candidate")

        response = self.client.get("/api/v1/discovery")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "ADULT_VERIFICATION_REQUIRED")

    def test_expired_provider_evidence_cannot_enable_discovery(self):
        evidence = self.viewer.verification_record
        evidence.expires_at = timezone.now() - timedelta(seconds=1)
        evidence.save(update_fields=("expires_at",))
        create_eligible_account("candidate")

        response = self.client.get("/api/v1/discovery")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "ADULT_VERIFICATION_REQUIRED")

    def test_small_cohort_returns_empty_without_exact_count(self):
        for index in range(4):
            create_eligible_account(f"small-{index}")

        response = self.client.get("/api/v1/discovery")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"results": [], "nextCursor": None})

    def test_discovery_requires_active_explicit_discovery_consent(self):
        candidates = [create_eligible_account(f"consent-{index}") for index in range(5)]
        ConsentRecord.objects.filter(
            account=candidates[0], purpose=ConsentRecord.Purpose.DISCOVERY
        ).update(withdrawn_at=timezone.now())

        response = self.client.get("/api/v1/discovery")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"results": [], "nextCursor": None})

    def test_interactive_features_require_current_terms_acceptance(self):
        ConsentRecord.objects.filter(
            account=self.viewer, purpose=ConsentRecord.Purpose.TERMS
        ).delete()
        for index in range(5):
            create_eligible_account(f"terms-{index}")

        response = self.client.get("/api/v1/discovery")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "TERMS_CONSENT_REQUIRED")

    def test_narrow_age_filter_is_rejected(self):
        response = self.client.get("/api/v1/discovery?ageMin=25&ageMax=30")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "INVALID_REQUEST")

    def test_discovery_cursor_pages_do_not_repeat_cards(self):
        for index in range(5):
            create_eligible_account(f"paged-{index}")

        first_page = self.client.get("/api/v1/discovery?pageSize=2")
        next_cursor = first_page.data["nextCursor"]
        second_page = self.client.get(
            f"/api/v1/discovery?{urlencode({'pageSize': 2, 'cursor': next_cursor})}"
        )

        first_tokens = {card["candidateToken"] for card in first_page.data["results"]}
        second_tokens = {card["candidateToken"] for card in second_page.data["results"]}
        self.assertEqual(len(first_tokens), 2)
        self.assertEqual(len(second_tokens), 2)
        self.assertFalse(first_tokens & second_tokens)

    def test_expired_candidate_token_cleanup_removes_only_expired_rows(self):
        candidate = create_eligible_account("cleanup")
        expired_raw = secrets.token_urlsafe(32)
        valid_raw = secrets.token_urlsafe(32)
        CandidateToken.objects.create(
            viewer=self.viewer,
            candidate=candidate,
            token_digest=hashlib.sha256(expired_raw.encode()).hexdigest(),
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        CandidateToken.objects.create(
            viewer=self.viewer,
            candidate=create_eligible_account("cleanup-valid"),
            token_digest=hashlib.sha256(valid_raw.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        output = StringIO()
        call_command("purge_expired_candidate_tokens", stdout=output)

        self.assertEqual(CandidateToken.objects.count(), 1)
        self.assertIn("Deleted 1 expired", output.getvalue())
