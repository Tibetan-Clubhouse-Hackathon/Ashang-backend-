import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import ConsentRecord, User, VerificationRecord
from connections.models import Connection, ConnectionRequest
from profiles.models import CandidateToken, Profile
from safety.models import Report


def create_eligible_account(name, discoverable=True):
    user = User.objects.create_user(
        username=name,
        email=f"{name}@example.test",
        password="a-strong-password",
        status=User.Status.ACTIVE,
        adult_verification_status=User.AdultVerificationStatus.VERIFIED_ADULT,
        adult_verified_at=timezone.now(),
    )
    VerificationRecord.objects.create(
        account=user,
        provider_name="approved-test-provider",
        provider_reference=f"test-verification-{name}",
        status=VerificationRecord.Status.VERIFIED_ADULT,
    )
    ConsentRecord.objects.create(
        account=user,
        purpose=ConsentRecord.Purpose.TERMS,
        terms_version=settings.TERMS_VERSION,
        accepted_at=timezone.now(),
    )
    Profile.objects.create(
        account=user,
        age_years=28,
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


class ConnectionFlowTests(APITestCase):
    def setUp(self):
        self.requester = create_eligible_account("requester")
        self.recipient = create_eligible_account("recipient")
        self.client.force_authenticate(self.requester)

    def issue_candidate_token(self):
        raw_token = secrets.token_urlsafe(32)
        CandidateToken.objects.create(
            viewer=self.requester,
            candidate=self.recipient,
            token_digest=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        return raw_token

    def create_request(self):
        response = self.client.post(
            "/api/v1/connection-requests",
            {"candidateToken": self.issue_candidate_token()},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        return response.data["requestId"]

    def test_request_requires_explicit_recipient_acceptance(self):
        request_id = self.create_request()
        self.assertEqual(Connection.objects.count(), 0)
        self.assertEqual(
            ConnectionRequest.objects.get(pk=request_id).status,
            ConnectionRequest.Status.PENDING,
        )

        requester_decision = self.client.post(
            f"/api/v1/connection-requests/{request_id}/decision",
            {"decision": "ACCEPT"},
            format="json",
        )
        self.assertEqual(requester_decision.status_code, 404)

        self.client.force_authenticate(self.recipient)
        response = self.client.post(
            f"/api/v1/connection-requests/{request_id}/decision",
            {"decision": "ACCEPT"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], Connection.Status.ACTIVE)
        self.assertNotIn("accountId", response.data)
        self.assertEqual(Connection.objects.filter(status=Connection.Status.ACTIVE).count(), 1)
        retried = self.client.post(
            f"/api/v1/connection-requests/{request_id}/decision",
            {"decision": "ACCEPT"},
            format="json",
        )
        self.assertEqual(retried.status_code, 200)
        self.assertEqual(retried.data["connectionId"], response.data["connectionId"])

    def test_request_retries_do_not_create_duplicate_requests(self):
        first = self.client.post(
            "/api/v1/connection-requests",
            {"candidateToken": self.issue_candidate_token()},
            format="json",
        )
        second = self.client.post(
            "/api/v1/connection-requests",
            {"candidateToken": self.issue_candidate_token()},
            format="json",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["requestId"], second.data["requestId"])
        self.assertEqual(ConnectionRequest.objects.count(), 1)

    def test_candidate_tokens_are_viewer_scoped_and_expire(self):
        token = self.issue_candidate_token()
        other_viewer = create_eligible_account("other-viewer")
        self.client.force_authenticate(other_viewer)
        unauthorized = self.client.post(
            "/api/v1/connection-requests",
            {"candidateToken": token},
            format="json",
        )
        self.assertEqual(unauthorized.status_code, 404)

        self.client.force_authenticate(self.requester)
        expired_token = self.issue_candidate_token()
        CandidateToken.objects.filter(
            viewer=self.requester,
            candidate=self.recipient,
            used_at__isnull=True,
        ).update(expires_at=timezone.now() - timedelta(seconds=1))
        expired = self.client.post(
            "/api/v1/connection-requests",
            {"candidateToken": expired_token},
            format="json",
        )
        self.assertEqual(expired.status_code, 404)

    def test_expired_pending_request_can_be_replaced(self):
        first_id = self.create_request()
        ConnectionRequest.objects.filter(pk=first_id).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        replacement = self.client.post(
            "/api/v1/connection-requests",
            {"candidateToken": self.issue_candidate_token()},
            format="json",
        )

        self.assertEqual(replacement.status_code, 201)
        self.assertNotEqual(replacement.data["requestId"], first_id)
        self.assertEqual(
            ConnectionRequest.objects.get(pk=first_id).status,
            ConnectionRequest.Status.EXPIRED,
        )

    def test_messages_are_idempotent_and_block_revokes_access(self):
        request_id = self.create_request()
        self.client.force_authenticate(self.recipient)
        accepted = self.client.post(
            f"/api/v1/connection-requests/{request_id}/decision",
            {"decision": "ACCEPT"},
            format="json",
        )
        connection_id = accepted.data["connectionId"]

        self.client.force_authenticate(self.requester)
        client_message_id = "9442ba9b-0b2f-4ef8-b719-5f45e9bc9caa"
        message_url = f"/api/v1/connections/{connection_id}/messages"
        sent = self.client.post(
            message_url,
            {"clientMessageId": client_message_id, "body": "Hello."},
            format="json",
        )
        retried = self.client.post(
            message_url,
            {"clientMessageId": client_message_id, "body": "Hello."},
            format="json",
        )

        self.assertEqual(sent.status_code, 201)
        self.assertEqual(retried.status_code, 200)
        self.assertEqual(sent.data["messageId"], retried.data["messageId"])
        self.assertNotIn("sender", sent.data)

        report = self.client.post(
            "/api/v1/safety/reports",
            {"connectionId": connection_id, "reason": "HARASSMENT", "details": "Test report"},
            format="json",
        )
        self.assertEqual(report.status_code, 201)
        self.assertEqual(Report.objects.get(pk=report.data["reportId"]).subject, self.recipient)

        blocked = self.client.post(
            "/api/v1/safety/blocks",
            {"connectionId": connection_id},
            format="json",
        )
        self.assertEqual(blocked.status_code, 201)
        self.assertEqual(Connection.objects.get(pk=connection_id).status, Connection.Status.CLOSED)
        self.assertEqual(self.client.get(message_url).status_code, 404)
