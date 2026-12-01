from django.contrib.auth import authenticate
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import UserProfile
from .serializers import (
    UserProfileSerializer,
    RegisterSerializer,
    LoginSerializer,
    UpdateFCMTokenSerializer,
)


def _issue_tokens(user: UserProfile, two_fa_verified: bool = False) -> dict:
    refresh = RefreshToken.for_user(user)
    refresh['is_superadmin'] = bool(user.is_superadmin)
    refresh['2fa_verified'] = bool(two_fa_verified or (user.is_superadmin and not user.totp_secret))
    return {
        'refresh': str(refresh),
        'access': str(refresh.access_token),
    }


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        tokens = _issue_tokens(user)
        return Response(
            {
                **tokens,
                'user': UserProfileSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        identifier = serializer.validated_data.get('email') or serializer.validated_data.get('username')
        password = serializer.validated_data['password']
        totp_code = serializer.validated_data.get('totp_code', '')

        if not identifier:
            return Response(
                {'detail': 'Email or username is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = UserProfile.objects.filter(email__iexact=identifier).first()
        if user is None:
            user = UserProfile.objects.filter(username=identifier).first()

        if user is None:
            return Response({'detail': 'Invalid credentials.'}, status=status.HTTP_401_UNAUTHORIZED)

        authed = authenticate(request, username=user.username, password=password)
        if authed is None:
            return Response({'detail': 'Invalid credentials.'}, status=status.HTTP_401_UNAUTHORIZED)

        two_fa_verified = False
        if authed.is_superadmin and authed.totp_secret:
            try:
                import pyotp
                if totp_code and pyotp.TOTP(authed.totp_secret).verify(totp_code):
                    two_fa_verified = True
            except ImportError:
                two_fa_verified = False

        tokens = _issue_tokens(authed, two_fa_verified=two_fa_verified)
        return Response({
            **tokens,
            'user': UserProfileSerializer(authed).data,
        })


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get('refresh')
        if not refresh_token:
            return Response({'detail': 'refresh token required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except Exception:
            return Response({'detail': 'Invalid or expired refresh token.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'status': 'logged_out'})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)

    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class UpdateFCMTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = UpdateFCMTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request.user.fcm_token = serializer.validated_data['fcm_token']
        request.user.save(update_fields=['fcm_token'])
        return Response({'status': 'ok'})


class Verify2FAView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not request.user.is_superadmin:
            return Response({'detail': 'SuperAdmin required.'}, status=status.HTTP_403_FORBIDDEN)
        code = request.data.get('totp_code', '')
        if not request.user.totp_secret:
            tokens = _issue_tokens(request.user, two_fa_verified=True)
            return Response({'verified': True, **tokens})
        try:
            import pyotp
            if pyotp.TOTP(request.user.totp_secret).verify(code):
                tokens = _issue_tokens(request.user, two_fa_verified=True)
                return Response({'verified': True, **tokens})
        except ImportError:
            pass
        return Response({'detail': 'Invalid 2FA code.'}, status=status.HTTP_400_BAD_REQUEST)
