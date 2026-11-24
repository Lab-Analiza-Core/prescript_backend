from django.urls import path, register_converter

from api.views.loyalty_views import LoyaltyProxyView, PublicLoyaltyConfirmationView


class LoyaltyTokenConverter:
    regex = r"[A-Za-z0-9_-]{16,128}"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return str(value)


register_converter(LoyaltyTokenConverter, "loyalty_token")


urlpatterns = [
    path("loyalty/summary", LoyaltyProxyView.as_view(route_name="summary"), name="loyalty-summary"),
    path("loyalty/sync", LoyaltyProxyView.as_view(route_name="sync"), name="loyalty-sync"),
    path("loyalty/movements", LoyaltyProxyView.as_view(route_name="movements"), name="loyalty-movements"),
    path("loyalty/doctors", LoyaltyProxyView.as_view(route_name="doctors"), name="loyalty-doctors"),
    path("loyalty/regions", LoyaltyProxyView.as_view(route_name="regions"), name="loyalty-regions"),
    path("loyalty/region", LoyaltyProxyView.as_view(route_name="region"), name="loyalty-region"),
    path("loyalty/home", LoyaltyProxyView.as_view(route_name="home"), name="loyalty-home"),
    path("loyalty/categories", LoyaltyProxyView.as_view(route_name="categories"), name="loyalty-categories"),
    path("loyalty/rewards", LoyaltyProxyView.as_view(route_name="rewards"), name="loyalty-rewards"),
    path("loyalty/rewards/<int:id>", LoyaltyProxyView.as_view(route_name="reward-detail"), name="loyalty-reward-detail"),
    path("loyalty/cart/validate", LoyaltyProxyView.as_view(route_name="cart-validate"), name="loyalty-cart-validate"),
    path("loyalty/requests", LoyaltyProxyView.as_view(route_name="requests"), name="loyalty-requests"),
    path("loyalty/requests/<int:id>", LoyaltyProxyView.as_view(route_name="request-detail"), name="loyalty-request-detail"),
    path("loyalty/requests/<int:id>/cancel", LoyaltyProxyView.as_view(route_name="request-cancel"), name="loyalty-request-cancel"),
    path(
        "loyalty/requests/<int:id>/confirmation",
        LoyaltyProxyView.as_view(route_name="request-confirmation"),
        name="loyalty-request-confirmation",
    ),
    path(
        "loyalty/confirm/<loyalty_token:token>",
        PublicLoyaltyConfirmationView.as_view(),
        name="loyalty-confirm",
    ),
]
