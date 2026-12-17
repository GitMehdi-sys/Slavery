import base64
import hashlib
import hmac
import io
import json
import time
from unittest.mock import patch
import numpy as np
from PIL import Image
from django.conf import settings
from django.test import TestCase
from rest_framework.test import APIClient

from apps.detections.models import DetectionLog
from services.agents import ConductEventOrchestrator
from apps.alerts.models import AlertLog, AuditLog
from apps.gamification.models import Achievement, UserAchievement
from apps.identity.models import AnonymousIdentity
from apps.karma.models import ScoringRule, KarmaTransaction
from apps.users.models import UserProfile
from services.identity_resolver import IdentityResolverService, normalize_embedding
from services.karma_engine import KarmaEngineService, _mem_cooldowns, _mem_daily_caps


def _make_unit_vec(seed: int, dim: int = 512) -> list[float]:
    rng = np.random.default_rng(seed)
    vec = rng.normal(size=dim).astype(np.float32)
    return normalize_embedding(vec.tolist())


def _make_textured_selfie_b64() -> str:
    rng = np.random.default_rng(42)
    arr = rng.integers(30, 220, size=(128, 128, 3), dtype=np.uint8)
    img = Image.fromarray(arr, mode='RGB')
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')


def _make_flat_selfie_b64() -> str:
    img = Image.new('RGB', (128, 128), color=(128, 128, 128))
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return base64.b64encode(buf.getvalue()).decode('utf-8')


class GamifiedKarmaSystemTests(TestCase):
    def setUp(self):
        _mem_cooldowns.clear()
        _mem_daily_caps.clear()
        self.client = APIClient()

        self.user = UserProfile.objects.create_user(
            username='cyber',
            email='cyber@example.com',
            password='StrongPassword123!',
            gamertag='CyberSamurai',
        )
        self.admin = UserProfile.objects.create_user(
            username='overlord',
            email='admin@example.com',
            password='StrongPassword123!',
            gamertag='Overlord',
            is_superadmin=True,
        )
        self.rule_help = ScoringRule.objects.create(
            action_key='helping',
            label='Helping Someone',
            point_delta=10,
            description_template='Helped someone ({delta})',
            cooldown_seconds=60,
            daily_cap=2,
            is_active=True,
        )
        self.rule_litter = ScoringRule.objects.create(
            action_key='littering',
            label='Littering',
            point_delta=-5,
            description_template='Littered ({delta})',
            cooldown_seconds=60,
            daily_cap=5,
            is_active=True,
        )
        self.ach = Achievement.objects.create(
            code='KARMA_10',
            title='First Good Deed',
            description='Reach 10 karma',
            badge_icon_url='https://example.com/badge.png',
            criteria_json={'total_karma_gte': 10},
        )

    def _auth(self, email, password, totp_code=''):
        resp = self.client.post('/api/v1/auth/login/', {
            'email': email,
            'password': password,
            'totp_code': totp_code,
        }, format='json')
        self.assertEqual(resp.status_code, 200)
        return resp.data['access'], resp.data['refresh']

    def test_auth_register_login_me_and_logout(self):
        res = self.client.post('/api/v1/auth/register/', {
            'email': 'newuser@example.com',
            'password': 'StrongPassword123!',
            'gamertag': 'NeonNinja',
        }, format='json')
        self.assertEqual(res.status_code, 201)
        access = res.data['access']
        refresh = res.data['refresh']

        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        me = self.client.get('/api/v1/auth/me/')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data['gamertag'], 'NeonNinja')

        out = self.client.post('/api/v1/auth/logout/', {'refresh': refresh}, format='json')
        self.assertEqual(out.status_code, 200)

    def test_enroll_face_liveness_and_claim_lifecycle(self):
        access, _ = self._auth('cyber@example.com', 'StrongPassword123!')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

        # Flat image fails liveness
        bad = self.client.post('/api/v1/identity/enroll-face/', {
            'selfie_base64': _make_flat_selfie_b64(),
        }, format='json')
        self.assertEqual(bad.status_code, 400)

        # Textured selfie succeeds
        good = self.client.post('/api/v1/identity/enroll-face/', {
            'selfie_base64': _make_textured_selfie_b64(),
        }, format='json')
        self.assertEqual(good.status_code, 200)
        self.assertTrue(good.data['face_enrolled'])

        # Test direct embedding claim >= 0.75
        vec = _make_unit_vec(7)
        self.user.face_embedding = vec
        self.user.save(update_fields=['face_embedding'])

        anon = AnonymousIdentity.objects.create(
            alias='Inconnu_#7777',
            centroid_embedding=vec,
            total_karma=25,
        )
        KarmaTransaction.objects.create(
            anonymous_identity=anon,
            rule=self.rule_help,
            delta=25,
            description='Pre-signup good deed',
            node_id='node-1',
            balance_after=25,
        )

        preview = self.client.get('/api/v1/identity/claim/preview/')
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.data['match_found'])
        self.assertEqual(preview.data['anonymous_alias'], 'Inconnu_#7777')

        confirm = self.client.post('/api/v1/identity/claim/confirm/', {
            'anonymous_identity_id': anon.id,
        }, format='json')
        self.assertEqual(confirm.status_code, 200)
        self.assertTrue(confirm.data['claimed'])
        self.user.refresh_from_db()
        self.assertEqual(self.user.total_karma, 25)

    def test_claim_borderline_raises_pending_review(self):
        access, _ = self._auth('cyber@example.com', 'StrongPassword123!')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

        v1 = np.array(_make_unit_vec(10), dtype=np.float32)
        v2 = np.array(_make_unit_vec(11), dtype=np.float32)
        # Construct v_borderline with cosine similarity ~0.65 to v1
        v_border = normalize_embedding((0.65 * v1 + 0.76 * v2).tolist())

        self.user.face_enrolled = True
        self.user.face_embedding = v1.tolist()
        self.user.save()

        anon = AnonymousIdentity.objects.create(
            alias='Inconnu_#5566',
            centroid_embedding=v_border,
            total_karma=15,
        )
        resp = self.client.post('/api/v1/identity/claim/confirm/', {
            'anonymous_identity_id': anon.id,
        }, format='json')
        self.assertEqual(resp.status_code, 202)
        self.assertTrue(resp.data['pending_review'])
        anon.refresh_from_db()
        self.assertEqual(anon.claim_status, 'pending_review')

    def test_karma_engine_cooldown_cap_and_achievements(self):
        engine = KarmaEngineService()
        tx1 = engine.process_event('user', self.user.id, 'helping', 'edge-01')
        self.assertIsNotNone(tx1)
        self.assertEqual(tx1['delta'], 10)

        # Immediately repeating within 60s cooldown is blocked
        tx2 = engine.process_event('user', self.user.id, 'helping', 'edge-01')
        self.assertIsNone(tx2)

        self.user.refresh_from_db()
        self.assertEqual(self.user.total_karma, 10)
        self.assertTrue(UserAchievement.objects.filter(user=self.user, achievement=self.ach).exists())

    def test_batch_ingest_hmac_and_pipeline(self):
        vec = _make_unit_vec(99)
        body_dict = {
            'node_id': 'edge-cam-01',
            'timestamp': 1700000000.0,
            'events': [
                {
                    'stream_id': 0,
                    'track_id': 12,
                    'action_detected': 'helping',
                    'confidence': 0.94,
                    'face_detected': True,
                    'face_embedding': vec,
                    'bbox': [10, 20, 100, 200],
                }
            ],
        }
        raw_body = json.dumps(body_dict).encode('utf-8')

        # Missing signature -> 401
        bad = self.client.post(
            '/api/v1/nodes/events/batch/',
            data=raw_body,
            content_type='application/json',
        )
        self.assertEqual(bad.status_code, 401)

        timestamp = str(int(time.time()))
        path = '/api/v1/nodes/events/batch/'
        message = b'\n'.join([timestamp.encode(), b'POST', path.encode(), raw_body])
        sig = hmac.new(settings.NODE_HMAC_SECRET.encode(), message, hashlib.sha256).hexdigest()
        # Exercise the same review stages in-process without requiring a broker.
        with patch('tasks.celery_tasks.resolve_identity_and_score.delay', side_effect=ConductEventOrchestrator().run):
            ok = self.client.post(
                path, data=raw_body, content_type='application/json',
                HTTP_X_NODE_SIGNATURE=sig, HTTP_X_NODE_TIMESTAMP=timestamp,
            )
        self.assertEqual(ok.status_code, 202)
        self.assertEqual(DetectionLog.objects.get().review_status, 'pending')
        self.assertEqual(AnonymousIdentity.objects.get().total_karma, 0)
        self.assertFalse(KarmaTransaction.objects.exists())

    def test_superadmin_permissions_override_audit_and_public_privacy(self):
        user_token, _ = self._auth('cyber@example.com', 'StrongPassword123!')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {user_token}')
        denied = self.client.get('/api/v1/admin/rules/')
        self.assertEqual(denied.status_code, 403)

        admin_token, _ = self._auth('admin@example.com', 'StrongPassword123!')
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {admin_token}')

        override = self.client.post('/api/v1/admin/karma/override/', {
            'target_type': 'user',
            'target_id': self.user.id,
            'delta': 120,
            'reason': 'Heroic rescue documented offline',
        }, format='json')
        self.assertEqual(override.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.total_karma, 120)
        self.assertEqual(self.user.level, 'guardian')
        self.assertTrue(AuditLog.objects.filter(action_type='KARMA_OVERRIDE').exists())

        # Alert send succeeds when 2FA satisfied
        sent = self.client.post('/api/v1/admin/alerts/send/', {
            'target_type': 'all',
            'level': 'info',
            'title': 'System Notice',
            'message': 'Cameras calibrated.',
            'send_push': False,
        }, format='json')
        self.assertEqual(sent.status_code, 201)
        self.assertTrue(AlertLog.objects.filter(title='System Notice', is_broadcast=True).exists())

        # Public leaderboard never exposes email or face_embedding
        self.client.credentials()
        lb = self.client.get('/api/v1/karma/leaderboard/')
        self.assertEqual(lb.status_code, 200)
        serialized = json.dumps(lb.data)
        self.assertNotIn('cyber@example.com', serialized)
        self.assertNotIn('face_embedding', serialized)
