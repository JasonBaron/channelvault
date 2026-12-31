"""membership platform views"""

from json import JSONDecodeError

from appsettings.serializers import TokenResponseSerializer
from appsettings.serializers_mb import MembershipProfileSerializer
from appsettings.src.membership import Membership, MissingMembershipToken
from common.serializers import ErrorResponseSerializer
from common.src.credentials import managed
from common.src.ta_redis import RedisArchivist
from common.views_base import AdminOnly, ApiBaseView
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response


class MembershipProfileView(ApiBaseView):
    """resolves to /api/appsettings/membership/profile/
    GET: get profile status
    """

    permission_classes = [AdminOnly]

    @staticmethod
    @extend_schema(
        responses={
            200: OpenApiResponse(MembershipProfileSerializer()),
            400: OpenApiResponse(
                ErrorResponseSerializer(), description="bad request"
            ),
        }
    )
    def get(request):
        """get profile"""

        try:
            profile_response = Membership().get_profile()
        except MissingMembershipToken:
            return Response(
                {"error": "Membership token required."}, status=400
            )

        try:
            response_json = profile_response.json()
        except JSONDecodeError:
            code = profile_response.status_code
            message = f"Connection to remote server failed: {code}"
            error_message = {"message": message}
            return Response(error_message, status=400)

        if profile_response.status_code == 403:
            message = response_json.get("detail", "undefined error")
            error_message = {"message": message}
            return Response(error_message, status=400)

        serializer = MembershipProfileSerializer(data=response_json)
        serializer.is_valid(raise_exception=True)

        return Response(serializer.data)


class MembershipSubscriptionSync(ApiBaseView):
    """resolves to /api/appsettings/membership/sync/
    POST: trigger sync task
    """

    permission_classes = [AdminOnly]

    @staticmethod
    def post(request):
        """post request"""
        try:
            response = Membership().sync_subs()
        except MissingMembershipToken:
            return Response(
                {"error": "Membership token required."}, status=400
            )

        if not response.ok:
            try:
                response_json = response.json()
                message = response_json.get("detail", "undefined error")
            except JSONDecodeError:
                code = response.status_code
                message = f"Connection to remote server failed: {code}"

            error_message = {"message": message}
            return Response(error_message, status=400)

        return Response(status=204)


class MembershipToken(ApiBaseView):
    """resolves to /api/appsettings/membership/token/
    GET: get credential status
    POST: add token
    DELETE: delete token
    """

    permission_classes = [AdminOnly]

    def get(self, request):
        """Report status only. Never return a stored credential."""
        return Response(
            {
                "configured": bool(Membership.token()),
                "locked": managed(Membership.OVERRIDE),
            }
        )

    def post(self, request):
        if managed(Membership.OVERRIDE):
            return Response({"error": "Managed by deployment."}, status=409)
        serializer = TokenResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]
        if not token:
            return Response({"error": "Missing token."}, status=400)
        RedisArchivist().set_message(
            Membership.REDIS_KEY, message={"token": token}, save=True
        )
        return self.get(request)

    def delete(self, request):
        if managed(Membership.OVERRIDE):
            return Response({"error": "Managed by deployment."}, status=409)
        RedisArchivist().del_message(Membership.REDIS_KEY, save=True)
        return Response(status=204)
