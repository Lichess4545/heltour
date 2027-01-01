from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from heltour.tournament.models import ApiKey


class ApiKeyPermission(BasePermission):
    permission: str

    def has_permission(self, request: Request, view: APIView) -> bool:
        api_key = request.auth
        return isinstance(api_key, ApiKey) and api_key.has_perm(self.permission)


class CanFindPlayersByEmail(ApiKeyPermission):
    permission = "tournament.find_player_by_email"


class CanLinkChatAccounts(ApiKeyPermission):
    permission = "tournament.link_chat_account"


class CanRecordPlayerContact(ApiKeyPermission):
    permission = "tournament.record_player_contact"


class CanSetPlayerAvailability(ApiKeyPermission):
    permission = "tournament.set_player_availability"


class CanAssignAlternates(ApiKeyPermission):
    permission = "tournament.assign_alternate"


class CanUpdatePairings(ApiKeyPermission):
    permission = "tournament.update_pairing"
