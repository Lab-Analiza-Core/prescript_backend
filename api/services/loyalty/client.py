import logging
from dataclasses import dataclass

import requests
from django.conf import settings
from rest_framework.exceptions import APIException


logger = logging.getLogger(__name__)

UNAVAILABLE_MESSAGE = "El canje de puntos no está disponible"
UPSTREAM_ERROR_MESSAGE = "Interactive Core no responde. Intente más tarde."
PASSTHROUGH_ERROR_STATUSES = {400, 404, 409, 410, 422, 429}


class LoyaltyUnavailable(APIException):
    status_code = 503
    default_detail = UNAVAILABLE_MESSAGE
    default_code = "loyalty_unavailable"


class LoyaltyUpstreamUnavailable(APIException):
    status_code = 503
    default_detail = UPSTREAM_ERROR_MESSAGE
    default_code = "loyalty_upstream_unavailable"


@dataclass(frozen=True)
class LoyaltyPortalResponse:
    status_code: int
    data: object


class LoyaltyPortalClient:
    def __init__(self):
        self.base_url = settings.INTERACTIVE_CORE_LOYALTY_API_URL.rstrip("/")
        self.service_key = settings.INTERACTIVE_CORE_LOYALTY_SERVICE_KEY
        self.timeout = settings.INTERACTIVE_CORE_LOYALTY_TIMEOUT

    def request(self, method, path, *, params=None, json=None, headers=None):
        if not self.base_url:
            raise LoyaltyUnavailable()

        request_headers = dict(headers or {})
        request_headers.update(
            {
                "Accept": "application/json",
                "X-Prescript-Service-Key": self.service_key,
            }
        )
        try:
            response = requests.request(
                method,
                f"{self.base_url}/{path.lstrip('/')}",
                params=params,
                json=json,
                headers=request_headers,
                timeout=self.timeout,
            )
        except requests.RequestException:
            logger.warning("Interactive Core no respondió al pedido de fidelización.")
            raise LoyaltyUpstreamUnavailable()

        if response.status_code in {401, 403}:
            logger.error(
                "Interactive Core rechazó las credenciales del servicio de fidelización (HTTP %s).",
                response.status_code,
            )
            raise LoyaltyUnavailable()
        if response.status_code >= 500:
            logger.warning("Interactive Core falló en fidelización (HTTP %s).", response.status_code)
            raise LoyaltyUpstreamUnavailable()
        if response.status_code >= 400 and response.status_code not in PASSTHROUGH_ERROR_STATUSES:
            logger.error("Interactive Core devolvió un estado no previsto en fidelización (HTTP %s).", response.status_code)
            raise LoyaltyUnavailable()

        try:
            data = None if response.status_code == 204 else response.json()
        except requests.exceptions.JSONDecodeError:
            # Una página HTML con 4xx no es la API: ruta que aún no existe, host rechazado o un proxy.
            # Interactive Core sí respondió, así que el aviso es "no disponible", no "no responde".
            logger.warning("Interactive Core devolvió una respuesta no JSON en fidelización (HTTP %s).", response.status_code)
            raise LoyaltyUnavailable()
        return LoyaltyPortalResponse(status_code=response.status_code, data=data)
