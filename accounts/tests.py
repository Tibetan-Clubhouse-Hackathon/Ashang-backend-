import json

from django.utils import timezone
from django.conf import settings
from rest_framework.test import APITestCase

from accounts.models import ConsentRecord, User
from profiles.models import Profile


class AccountApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="pending-user",
            email="pending@example.test",
            password="a-strong-password",
        )
        self.client.force_authenticate(self.user)

    def test_me_exposes_only_own_nonidentifying_account_state(self):
        response = self.client.get("/api/v1/me")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], User.Status.PENDING)
        self.assertEqual(response.data["verificationStatus"], User.AdultVerificationStatus.NOT_STARTED)
        self.assertFalse(response.data["discoveryEligible"])
        self.assertFalse(response.data["canConnect"])
        self.assertIsNone(response.data["profile"])
        self.assertNotIn("email", response.data)
        self.assertNotIn("username", response.data)

    def test_profile_saves_optional_attributes_and_records_consent_withdrawal(self):
        response = self.client.put(
            "/api/v1/me/profile",
            {"ageYears": 25, "heightCm": None, "weightKg": 63, "discoverable": True},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["heightCm"])
        self.assertTrue(response.data["discoverable"])
        consent = ConsentRecord.objects.get(account=self.user)
        self.assertEqual(consent.purpose, ConsentRecord.Purpose.DISCOVERY)
        self.assertIsNone(consent.withdrawn_at)

        response = self.client.put(
            "/api/v1/me/profile",
            {"ageYears": 26, "heightCm": None, "weightKg": None, "discoverable": False},
            format="json",
        )
        consent.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["discoverable"])
        self.assertIsNotNone(consent.withdrawn_at)

    def test_underage_profile_is_rejected_with_contract_error_shape(self):
        response = self.client.put(
            "/api/v1/me/profile",
            {"ageYears": 17, "discoverable": False},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "INVALID_REQUEST")
        self.assertTrue(response.data["requestId"].startswith("req_"))
        self.assertEqual(response.data["message"], "The request is invalid.")

    def test_verification_fails_closed_when_provider_is_not_configured(self):
        self.user.status = User.Status.ACTIVE
        self.user.save(update_fields=("status",))
        response = self.client.post("/api/v1/me/verification-session", {}, format="json")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "VERIFICATION_PROVIDER_UNAVAILABLE")
        self.assertTrue(response.data["requestId"].startswith("req_"))

    def test_terms_must_be_current_and_acceptance_is_idempotent(self):
        body = {"termsVersion": settings.TERMS_VERSION}
        first = self.client.post("/api/v1/me/terms-consent", body, format="json")
        repeated = self.client.post("/api/v1/me/terms-consent", body, format="json")
        stale = self.client.post(
            "/api/v1/me/terms-consent",
            {"termsVersion": "obsolete"},
            format="json",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(stale.status_code, 409)
        self.assertTrue(self.client.get("/api/v1/me").data["termsAccepted"])
        self.assertEqual(
            ConsentRecord.objects.filter(
                account=self.user, purpose=ConsentRecord.Purpose.TERMS
            ).count(),
            1,
        )

    def test_account_export_streams_owned_data_without_caching(self):
        Profile.objects.create(account=self.user, age_years=25)
        response = self.client.get("/api/v1/me/export")

        payload = json.loads(b"".join(response.streaming_content))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="account-export.json"')
        self.assertEqual(payload["account"]["email"], self.user.email)
        self.assertEqual(payload["profile"]["ageYears"], 25)
        self.assertEqual(payload["sentMessages"], [])

    def test_deletion_hides_profile_and_revokes_authentication(self):
        self.client.put(
            "/api/v1/me/profile",
            {"ageYears": 25, "discoverable": True},
            format="json",
        )
        response = self.client.delete("/api/v1/me")
        self.user.refresh_from_db()
        profile = Profile.objects.get(account=self.user)

        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.user.status, User.Status.DELETION_PENDING)
        self.assertFalse(self.user.is_active)
        self.assertFalse(profile.discoverable)
        self.assertIsNotNone(ConsentRecord.objects.get(account=self.user).withdrawn_at)

    def test_deletion_prevents_refresh_token_rotation(self):
        self.client.force_authenticate(user=None)
        tokens = self.client.post(
            "/api/token/",
            {"username": self.user.username, "password": "a-strong-password"},
            format="json",
        ).data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        self.client.delete("/api/v1/me")
        self.client.credentials()

        response = self.client.post(
            "/api/token/refresh/",
            {"refresh": tokens["refresh"]},
            format="json",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "UNAUTHENTICATED")

    def test_jwt_login_returns_short_lived_bearer_tokens(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            "/api/token/",
            {"username": self.user.username, "password": "a-strong-password"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
