from dataclasses import dataclass

from api.models.organization_models import ORIGIN_INTERACTIVE_CORE
from api.roles import PRESCRIPT_ROLE_SECRETARY
from api.services.role_access import get_current_prescript_role


@dataclass(frozen=True)
class LoyaltySecretary:
    sid: int
    country_code: str


def get_loyalty_secretary(user):
    if get_current_prescript_role(user) != PRESCRIPT_ROLE_SECRETARY:
        return None
    profile = getattr(user, "secretary_portal_profile", None)
    if not profile or profile.status != "active":
        return None
    if profile.origin != ORIGIN_INTERACTIVE_CORE or not profile.secretaria_interactivecore_id:
        return None
    country_code = getattr(getattr(profile, "country", None), "code", "")
    if not country_code:
        return None
    return LoyaltySecretary(
        sid=profile.secretaria_interactivecore_id,
        country_code=country_code,
    )
