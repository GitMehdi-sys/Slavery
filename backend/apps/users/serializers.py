from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .models import UserProfile


class UserProfileSerializer(serializers.ModelSerializer):
    achievement_count = serializers.SerializerMethodField()

    class Meta:
        model = UserProfile
        fields = [
            'id', 'username', 'email', 'gamertag', 'bio', 'avatar_url',
            'face_enrolled', 'total_karma', 'karma_rank', 'level',
            'streak_days', 'last_active_date', 'is_superadmin',
            'achievement_count', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'username', 'email', 'face_enrolled', 'total_karma',
            'karma_rank', 'level', 'streak_days', 'last_active_date',
            'is_superadmin', 'created_at', 'updated_at',
        ]

    def get_achievement_count(self, obj) -> int:
        return obj.achievements.count()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])
    email = serializers.EmailField(required=True)

    class Meta:
        model = UserProfile
        fields = ['email', 'password', 'gamertag', 'username']
        extra_kwargs = {
            'username': {'required': False},
        }

    def validate_email(self, value):
        if UserProfile.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value.lower()

    def create(self, validated_data):
        email = validated_data['email']
        gamertag = validated_data['gamertag']
        username = validated_data.get('username') or gamertag
        if UserProfile.objects.filter(username=username).exists():
            username = f"{gamertag}_{UserProfile.objects.count() + 1}"
        user = UserProfile.objects.create_user(
            username=username,
            email=email,
            password=validated_data['password'],
            gamertag=gamertag,
        )
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField(required=False, allow_blank=True)
    username = serializers.CharField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True)
    totp_code = serializers.CharField(required=False, allow_blank=True)


class UpdateFCMTokenSerializer(serializers.Serializer):
    fcm_token = serializers.CharField(max_length=512, required=True)
