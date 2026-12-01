import logging
import random
from typing import Optional
import numpy as np
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.users.models import UserProfile
from apps.identity.models import AnonymousIdentity, FaceEmbeddingSample
from apps.karma.models import KarmaTransaction
from apps.detections.models import DetectionLog

log = logging.getLogger("slavery.identity_resolver")


def cosine_similarity(vec_a: list, vec_b: list) -> float:
    """Compute cosine similarity between two 512-d vectors safely."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    norm_a = float(np.linalg.norm(a))
    norm_b = float(np.linalg.norm(b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def normalize_embedding(vec: list) -> list:
    a = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(a))
    if norm > 0.0:
        a = a / norm
    return a.tolist()


class IdentityResolverService:
    """
    Resolves a 512-d face embedding to a registered user or anonymous identity.
    Uses cosine similarity via pgvector (production) or numpy (development).
    """

    USER_THRESHOLD = 0.70
    ANON_THRESHOLD = 0.60
    CLAIM_THRESHOLD = 0.75
    CLAIM_MANUAL_REVIEW = 0.55

    def __init__(self):
        cfg = getattr(settings, 'KARMA_CONFIG', {})
        self.USER_THRESHOLD = cfg.get('USER_MATCH_THRESHOLD', self.USER_THRESHOLD)
        self.ANON_THRESHOLD = cfg.get('ANON_MATCH_THRESHOLD', self.ANON_THRESHOLD)
        self.CLAIM_THRESHOLD = cfg.get('CLAIM_SIMILARITY_THRESHOLD', self.CLAIM_THRESHOLD)
        self.CLAIM_MANUAL_REVIEW = cfg.get('CLAIM_MANUAL_REVIEW_MIN', self.CLAIM_MANUAL_REVIEW)

    def resolve(self, embedding: list, node_id: str, sample_face_url: str = '') -> dict:
        """
        Main resolution pipeline. Returns:
        {"type": "user"|"anonymous", "id": int, "confidence": float, "created": bool}
        """
        norm_emb = normalize_embedding(embedding)

        user, user_sim = self._search_registered_users(norm_emb)
        if user is not None and user_sim >= self.USER_THRESHOLD:
            return {
                "type": "user",
                "id": user.id,
                "confidence": round(user_sim, 4),
                "created": False,
            }

        anon, anon_sim = self._search_anonymous_pool(norm_emb)
        if anon is not None and anon_sim >= self.ANON_THRESHOLD:
            self._update_centroid(anon, norm_emb)
            FaceEmbeddingSample.objects.create(
                identity=anon,
                embedding=norm_emb,
                node_id=node_id,
                similarity_score=round(anon_sim, 4),
            )
            return {
                "type": "anonymous",
                "id": anon.id,
                "confidence": round(anon_sim, 4),
                "created": False,
            }

        anon = self._create_anonymous(norm_emb, sample_face_url=sample_face_url)
        FaceEmbeddingSample.objects.create(
            identity=anon,
            embedding=norm_emb,
            node_id=node_id,
            similarity_score=1.0,
        )
        return {
            "type": "anonymous",
            "id": anon.id,
            "confidence": 1.0,
            "created": True,
        }

    def _search_registered_users(self, embedding: list) -> tuple[Optional[UserProfile], float]:
        """KNN search against UserProfile.face_embedding. Returns (user, similarity)."""
        best_user = None
        best_sim = -1.0
        candidates = UserProfile.objects.filter(face_enrolled=True).exclude(face_embedding__isnull=True)
        for user in candidates.iterator():
            sim = cosine_similarity(embedding, user.face_embedding)
            if sim > best_sim:
                best_sim = sim
                best_user = user
        return best_user, max(best_sim, 0.0)

    def _search_anonymous_pool(self, embedding: list) -> tuple[Optional[AnonymousIdentity], float]:
        """KNN search against AnonymousIdentity.centroid_embedding. Returns (anon, sim)."""
        best_anon = None
        best_sim = -1.0
        candidates = AnonymousIdentity.objects.filter(is_claimed=False)
        for anon in candidates.iterator():
            sim = cosine_similarity(embedding, anon.centroid_embedding)
            if sim > best_sim:
                best_sim = sim
                best_anon = anon
        return best_anon, max(best_sim, 0.0)

    def _create_anonymous(self, embedding: list, sample_face_url: str = '') -> AnonymousIdentity:
        """Create new Inconnu_#XXXX with this embedding as centroid."""
        for _ in range(20):
            code = random.randint(1000, 9999)
            alias = f"Inconnu_#{code}"
            if not AnonymousIdentity.objects.filter(alias=alias).exists():
                break
        else:
            alias = f"Inconnu_#{random.randint(100000, 999999)}"

        return AnonymousIdentity.objects.create(
            alias=alias,
            centroid_embedding=embedding,
            sample_face_url=sample_face_url,
            detection_count=1,
            last_seen=timezone.now(),
        )

    def _update_centroid(self, anon: AnonymousIdentity, new_embedding: list):
        """Rolling mean update of AnonymousIdentity.centroid_embedding."""
        n = max(anon.detection_count, 1)
        old_vec = np.asarray(anon.centroid_embedding, dtype=np.float32)
        new_vec = np.asarray(new_embedding, dtype=np.float32)
        if old_vec.shape == new_vec.shape:
            updated = ((old_vec * n) + new_vec) / (n + 1)
            norm = float(np.linalg.norm(updated))
            if norm > 0.0:
                updated = updated / norm
            anon.centroid_embedding = updated.tolist()
        anon.detection_count = n + 1
        anon.last_seen = timezone.now()
        anon.save(update_fields=['centroid_embedding', 'detection_count', 'last_seen'])

    def preview_claim(self, user_embedding: list) -> dict:
        """
        Called during mobile onboarding. Returns best matching unclaimed Inconnu.
        """
        if not user_embedding:
            return {"match_found": False, "reason": "No face embedding enrolled"}

        norm_emb = normalize_embedding(user_embedding)
        anon, sim = self._search_anonymous_pool(norm_emb)
        if anon is None or sim < self.CLAIM_MANUAL_REVIEW:
            return {
                "match_found": False,
                "confidence": round(sim, 4) if anon else 0.0,
            }

        tx_qs = KarmaTransaction.objects.filter(anonymous_identity=anon)
        total_actions = tx_qs.count()
        accumulated_points = tx_qs.aggregate(total=Sum('delta'))['total'] or anon.total_karma

        return {
            "match_found": True,
            "anonymous_identity_id": anon.id,
            "anonymous_alias": anon.alias,
            "confidence": round(sim, 4),
            "requires_manual_review": sim < self.CLAIM_THRESHOLD,
            "unclaimed_stats": {
                "total_actions": total_actions,
                "accumulated_points": accumulated_points,
                "detection_count": anon.detection_count,
                "first_seen": anon.first_seen.isoformat() if anon.first_seen else None,
                "last_seen": anon.last_seen.isoformat() if anon.last_seen else None,
                "sample_face_url": anon.sample_face_url,
            },
        }

    def confirm_claim(
        self,
        user: UserProfile,
        anonymous_id: int,
        force_admin_approve: bool = False,
    ) -> dict:
        """
        Merge AnonymousIdentity history into user account.
        Similarity must be >= 0.75 OR raise pending-admin-review flag.
        """
        anon = AnonymousIdentity.objects.get(id=anonymous_id)
        if anon.is_claimed:
            if anon.claimed_by_id == user.id:
                return {"claimed": True, "pending_review": False, "points_transferred": 0}
            raise ValueError("This anonymous identity has already been claimed.")

        sim = 1.0
        if not force_admin_approve:
            if not user.face_embedding:
                raise ValueError("User has not enrolled a face embedding.")
            sim = cosine_similarity(user.face_embedding, anon.centroid_embedding)

            if sim < self.CLAIM_MANUAL_REVIEW:
                raise ValueError(
                    f"Biometric similarity too low ({sim:.2f} < {self.CLAIM_MANUAL_REVIEW:.2f}). Claim rejected."
                )

            if sim < self.CLAIM_THRESHOLD:
                anon.claim_status = 'pending_review'
                anon.pending_claim_user = user
                anon.pending_claim_confidence = round(sim, 4)
                anon.save(update_fields=[
                    'claim_status', 'pending_claim_user', 'pending_claim_confidence'
                ])
                return {
                    "claimed": False,
                    "pending_review": True,
                    "confidence": round(sim, 4),
                    "anonymous_alias": anon.alias,
                    "message": "Similarity is borderline (0.55–0.75); flagged for SuperAdmin review.",
                }

        with transaction.atomic():
            anon = AnonymousIdentity.objects.select_for_update().get(id=anonymous_id)
            user_locked = UserProfile.objects.select_for_update().get(id=user.id)

            points_transferred = anon.total_karma
            KarmaTransaction.objects.filter(anonymous_identity=anon).update(
                user=user_locked,
                anonymous_identity=None,
            )
            DetectionLog.objects.filter(resolved_anonymous=anon).update(
                resolved_user=user_locked,
            )

            user_locked.total_karma += points_transferred
            user_locked.compute_level()
            user_locked.save(update_fields=['total_karma', 'level'])

            anon.is_claimed = True
            anon.claim_status = 'claimed'
            anon.claimed_by = user_locked
            anon.claimed_at = timezone.now()
            anon.pending_claim_user = None
            anon.save(update_fields=[
                'is_claimed', 'claim_status', 'claimed_by',
                'claimed_at', 'pending_claim_user',
            ])

        return {
            "claimed": True,
            "pending_review": False,
            "confidence": round(sim, 4),
            "anonymous_alias": anon.alias,
            "points_transferred": points_transferred,
            "new_total_karma": user_locked.total_karma,
            "new_level": user_locked.level,
        }
