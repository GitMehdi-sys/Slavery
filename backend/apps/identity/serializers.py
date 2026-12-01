from rest_framework import serializers
from .models import AnonymousIdentity


class EnrollFaceSerializer(serializers.Serializer):
    selfie_base64 = serializers.CharField(required=False, allow_blank=True)
    embedding = serializers.ListField(
        child=serializers.FloatField(), required=False, min_length=16, max_length=512
    )
    liveness_challenge_passed = serializers.BooleanField(required=False, default=True)


class ClaimConfirmSerializer(serializers.Serializer):
    anonymous_identity_id = serializers.IntegerField(required=True)


class AnonymousIdentitySerializer(serializers.ModelSerializer):
    action_count = serializers.SerializerMethodField()

    class Meta:
        model = AnonymousIdentity
        fields = [
            'id', 'alias', 'sample_face_url', 'total_karma',
            'is_claimed', 'claim_status', 'pending_claim_user',
            'pending_claim_confidence', 'first_seen', 'last_seen',
            'detection_count', 'expires_at', 'action_count',
        ]

    def get_action_count(self, obj) -> int:
        return obj.karma_transactions.count()
