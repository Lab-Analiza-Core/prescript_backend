from dataclasses import dataclass

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from api.services.loyalty import LoyaltyPortalClient
from api.services.loyalty.access import get_loyalty_secretary


@dataclass(frozen=True)
class LoyaltyRoute:
    methods: tuple
    upstream_path: str
    query_params: tuple = ()
    add_country: bool = False
    require_idempotency_key: bool = False
    public: bool = False


LOYALTY_ROUTES = {
    "summary": LoyaltyRoute(("GET",), "secretaries/<sid>/summary"),
    "sync": LoyaltyRoute(("POST",), "secretaries/<sid>/sync"),
    "movements": LoyaltyRoute(("GET",), "secretaries/<sid>/movements", ("from", "to", "type", "page")),
    "doctors": LoyaltyRoute(("GET",), "secretaries/<sid>/doctors"),
    "regions": LoyaltyRoute(("GET",), "regions", add_country=True),
    "region": LoyaltyRoute(("PUT",), "secretaries/<sid>/region"),
    "home": LoyaltyRoute(("GET",), "home", add_country=True),
    "categories": LoyaltyRoute(("GET",), "categories", add_country=True),
    # Por secretaria: "affordable" filtra contra su proyectado, que solo IC conoce.
    "rewards": LoyaltyRoute(
        ("GET",),
        "secretaries/<sid>/rewards",
        ("category", "q", "min_points", "max_points", "affordable", "page"),
        add_country=True,
    ),
    "reward-detail": LoyaltyRoute(("GET",), "reward/<id>"),
    "cart-validate": LoyaltyRoute(("POST",), "secretaries/<sid>/cart/validate"),
    "requests": LoyaltyRoute(
        ("GET", "POST"),
        "secretaries/<sid>/requests",
        ("status", "page"),
        require_idempotency_key=True,
    ),
    "request-detail": LoyaltyRoute(("GET",), "secretaries/<sid>/request/<id>"),
    "request-cancel": LoyaltyRoute(("POST",), "secretaries/<sid>/request/<id>/cancel"),
    "request-confirmation": LoyaltyRoute(("POST",), "secretaries/<sid>/request/<id>/confirmation"),
    "confirm": LoyaltyRoute(("GET", "POST"), "confirmations/<token>", public=True),
}


class LoyaltyProxyView(APIView):
    route_name = ""

    def get(self, request, **kwargs):
        return self._proxy(request, **kwargs)

    def post(self, request, **kwargs):
        return self._proxy(request, **kwargs)

    def put(self, request, **kwargs):
        return self._proxy(request, **kwargs)

    def _proxy(self, request, **path_values):
        route = LOYALTY_ROUTES[self.route_name]
        if request.method not in route.methods:
            return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)

        secretary = None
        if not route.public:
            secretary = get_loyalty_secretary(request.user)
            if secretary is None:
                return Response({"detail": "No tiene acceso al canje de puntos."}, status=status.HTTP_403_FORBIDDEN)

        path = route.upstream_path
        if secretary is not None:
            path = path.replace("<sid>", str(secretary.sid))
        for name, value in path_values.items():
            path = path.replace(f"<{name}>", str(value))

        params = {name: request.query_params[name] for name in route.query_params if name in request.query_params}
        if route.add_country:
            params["country"] = secretary.country_code

        headers = None
        if route.require_idempotency_key and request.method == "POST":
            idempotency_key = request.headers.get("Idempotency-Key", "").strip()
            if not idempotency_key:
                return Response(
                    {"detail": "El encabezado Idempotency-Key es obligatorio."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if len(idempotency_key) > 128:
                return Response(
                    {"detail": "El encabezado Idempotency-Key no puede superar 128 caracteres."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            headers = {"Idempotency-Key": idempotency_key}

        upstream = LoyaltyPortalClient().request(
            request.method,
            path,
            params=params or None,
            json=request.data if request.method in {"POST", "PUT"} else None,
            headers=headers,
        )
        return Response(upstream.data, status=upstream.status_code)


class PublicLoyaltyConfirmationView(LoyaltyProxyView):
    route_name = "confirm"
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "loyalty_confirm"
