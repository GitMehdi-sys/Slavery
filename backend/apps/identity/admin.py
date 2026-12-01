from django.contrib import admin
from .models import AnonymousIdentity, FaceEmbeddingSample


@admin.register(AnonymousIdentity)
class AnonymousIdentityAdmin(admin.ModelAdmin):
    list_display = (
        'alias', 'total_karma', 'is_claimed', 'claim_status',
        'claimed_by', 'detection_count', 'last_seen', 'expires_at',
    )
    list_filter = ('is_claimed', 'claim_status')
    search_fields = ('alias',)


@admin.register(FaceEmbeddingSample)
class FaceEmbeddingSampleAdmin(admin.ModelAdmin):
    list_display = ('identity', 'node_id', 'similarity_score', 'captured_at')
    list_filter = ('node_id',)
