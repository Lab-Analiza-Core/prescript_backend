from types import SimpleNamespace
from unittest import mock

import requests
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from api.roles import PRESCRIPT_ROLE_DOCTOR, PRESCRIPT_ROLE_SECRETARY
from api.services.loyalty import LoyaltyPortalResponse
from api.services.loyalty.access import LoyaltySecretary, get_loyalty_secretary


LOYALTY_SETTINGS = {
    "INTERACTIVE_CORE_LOYALTY_API_URL": "https://interactive.example/api/loyalty/portal",
    "INTERACTIVE_CORE_LOYALTY_SERVICE_KEY": "test-service-key",
    "INTERACTIVE_CORE_LOYALTY_TIMEOUT": 10,
}


@override_settings(**LOYALTY_SETTINGS)
class LoyaltyViewsTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=SimpleNamespace(is_authenticated=True))
        self.secretary = LoyaltySecretary(sid=17, country_code="HN")

    @mock.patch("api.views.loyalty_views.LoyaltyPortalClient.request")
    @mock.patch("api.views.loyalty_views.get_loyalty_secretary", return_value=None)
    def test_non_secretary_gets_403_without_calling_interactive_core(self, access_mock, request_mock):
        response = self.client.get(reverse("loyalty-summary"))

        self.assertEqual(response.status_code, 403)
        request_mock.assert_not_called()

    @mock.patch("api.views.loyalty_views.LoyaltyPortalClient.request")
    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    def test_sid_always_comes_from_profile(self, access_mock, request_mock):
        access_mock.return_value = self.secretary
        request_mock.return_value = LoyaltyPortalResponse(200, {"points": "10.00"})

        response = self.client.get(reverse("loyalty-summary"), {"sid": "999"})

        self.assertEqual(response.status_code, 200)
        request_mock.assert_called_once_with("GET", "secretaries/17/summary", params=None, json=None, headers=None)

    @mock.patch("api.views.loyalty_views.LoyaltyPortalClient.request")
    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    def test_only_allowed_params_are_forwarded_and_country_is_added(self, access_mock, request_mock):
        access_mock.return_value = self.secretary
        request_mock.return_value = LoyaltyPortalResponse(200, {"results": []})

        response = self.client.get(
            reverse("loyalty-rewards"),
            {"q": "locion", "page": "2", "secret": "discard", "country": "GT"},
        )

        self.assertEqual(response.status_code, 200)
        request_mock.assert_called_once_with(
            "GET",
            "secretaries/17/rewards",
            params={"q": "locion", "page": "2", "country": "HN"},
            json=None,
            headers=None,
        )

    @mock.patch("api.views.loyalty_views.LoyaltyPortalClient.request")
    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    def test_idempotency_key_is_required_and_forwarded(self, access_mock, request_mock):
        access_mock.return_value = self.secretary
        request_mock.return_value = LoyaltyPortalResponse(201, {"id": 8})
        url = reverse("loyalty-requests")

        missing = self.client.post(url, {"items": []}, format="json")
        too_long = self.client.post(
            url,
            {"items": []},
            format="json",
            HTTP_IDEMPOTENCY_KEY="x" * 129,
        )
        accepted = self.client.post(
            url,
            {"items": []},
            format="json",
            HTTP_IDEMPOTENCY_KEY="request-123",
        )

        self.assertEqual(missing.status_code, 400)
        self.assertEqual(too_long.status_code, 400)
        self.assertEqual(accepted.status_code, 201)
        request_mock.assert_called_once_with(
            "POST",
            "secretaries/17/requests",
            params=None,
            json={"items": []},
            headers={"Idempotency-Key": "request-123"},
        )

    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    @mock.patch("api.services.loyalty.client.requests.request")
    def test_validation_and_business_errors_keep_status_and_body(self, http_mock, access_mock):
        access_mock.return_value = self.secretary
        for error_status in (422, 409, 429):
            with self.subTest(status=error_status):
                http_mock.reset_mock()
                upstream = mock.Mock(status_code=error_status)
                upstream.json.return_value = {"detail": f"error-{error_status}"}
                http_mock.return_value = upstream

                response = self.client.post(reverse("loyalty-sync"), {}, format="json")

                self.assertEqual(response.status_code, error_status)
                self.assertEqual(response.json(), {"detail": f"error-{error_status}"})

    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    @mock.patch("api.services.loyalty.client.requests.request")
    def test_upstream_auth_errors_are_hidden_as_generic_503(self, http_mock, access_mock):
        access_mock.return_value = self.secretary
        for error_status in (401, 403):
            with self.subTest(status=error_status):
                http_mock.return_value = mock.Mock(status_code=error_status)

                response = self.client.get(reverse("loyalty-summary"))

                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "El canje de puntos no está disponible"})

    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    @mock.patch("api.services.loyalty.client.requests.request")
    def test_request_exceptions_and_5xx_become_upstream_503(self, http_mock, access_mock):
        access_mock.return_value = self.secretary
        for upstream_result in (
            requests.Timeout(),
            requests.TooManyRedirects(),
            mock.Mock(status_code=500),
        ):
            with self.subTest(result=type(upstream_result).__name__):
                if isinstance(upstream_result, Exception):
                    http_mock.side_effect = upstream_result
                else:
                    http_mock.side_effect = None
                    http_mock.return_value = upstream_result

                response = self.client.get(reverse("loyalty-summary"))

                self.assertEqual(response.status_code, 503)
                self.assertEqual(
                    response.json(),
                    {"detail": "Interactive Core no responde. Intente más tarde."},
                )

    @override_settings(INTERACTIVE_CORE_LOYALTY_API_URL="")
    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    @mock.patch("api.services.loyalty.client.requests.request")
    def test_missing_url_returns_503_without_http_call(self, http_mock, access_mock):
        access_mock.return_value = self.secretary

        response = self.client.get(reverse("loyalty-summary"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "El canje de puntos no está disponible"})
        http_mock.assert_not_called()

    @mock.patch("api.views.loyalty_views.get_loyalty_secretary")
    @mock.patch("api.services.loyalty.client.requests.request")
    def test_non_json_answer_means_unavailable_not_down(self, http_mock, access_mock):
        # Ruta que IC todavía no tiene, o un 400 de host rechazado: llega HTML, no la API.
        access_mock.return_value = self.secretary
        for error_status in (400, 404):
            with self.subTest(status=error_status):
                upstream = mock.Mock(status_code=error_status)
                upstream.json.side_effect = requests.exceptions.JSONDecodeError("no es JSON", "<html>", 0)
                http_mock.return_value = upstream

                response = self.client.get(reverse("loyalty-summary"))

                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "El canje de puntos no está disponible"})

    @mock.patch("api.views.loyalty_views.LoyaltyPortalClient.request")
    def test_public_confirmation_works_without_session(self, request_mock):
        public_client = APIClient()
        request_mock.return_value = LoyaltyPortalResponse(200, {"number": "FID-HN-1"})

        response = public_client.get(reverse("loyalty-confirm", kwargs={"token": "safe-token-123456"}))

        self.assertEqual(response.status_code, 200)
        request_mock.assert_called_once_with(
            "GET",
            "confirmations/safe-token-123456",
            params=None,
            json=None,
            headers=None,
        )

    @mock.patch("api.views.loyalty_views.LoyaltyPortalClient.request")
    def test_invalid_confirmation_tokens_return_404_without_calling_interactive_core(self, request_mock):
        public_client = APIClient()

        for token_path in ("..", "abcdefghijklmnop%3F", "short"):
            with self.subTest(token=token_path):
                response = public_client.get(f"/api/v1/loyalty/confirm/{token_path}")
                self.assertEqual(response.status_code, 404)

        request_mock.assert_not_called()


class LoyaltyAccessTests(SimpleTestCase):
    def _user(self, **profile_changes):
        values = {
            "status": "active",
            "origin": "interactive_core",
            "secretaria_interactivecore_id": 17,
            "country": SimpleNamespace(code="HN"),
        }
        values.update(profile_changes)
        return SimpleNamespace(secretary_portal_profile=SimpleNamespace(**values))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_DOCTOR)
    def test_requires_secretary_role(self, role_mock):
        self.assertIsNone(get_loyalty_secretary(self._user()))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_SECRETARY)
    def test_requires_profile(self, role_mock):
        self.assertIsNone(get_loyalty_secretary(SimpleNamespace()))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_SECRETARY)
    def test_requires_active_profile(self, role_mock):
        self.assertIsNone(get_loyalty_secretary(self._user(status="inactive")))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_SECRETARY)
    def test_requires_interactive_core_origin(self, role_mock):
        self.assertIsNone(get_loyalty_secretary(self._user(origin="external")))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_SECRETARY)
    def test_requires_interactive_core_sid(self, role_mock):
        self.assertIsNone(get_loyalty_secretary(self._user(secretaria_interactivecore_id=None)))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_SECRETARY)
    def test_requires_country(self, role_mock):
        self.assertIsNone(get_loyalty_secretary(self._user(country=None)))

    @mock.patch("api.services.loyalty.access.get_current_prescript_role", return_value=PRESCRIPT_ROLE_SECRETARY)
    def test_returns_sid_and_country(self, role_mock):
        self.assertEqual(get_loyalty_secretary(self._user()), LoyaltySecretary(sid=17, country_code="HN"))
