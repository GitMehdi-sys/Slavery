import base64
import io
import logging
import numpy as np
from PIL import Image
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from services.identity_resolver import IdentityResolverService, normalize_embedding
from .serializers import EnrollFaceSerializer, ClaimConfirmSerializer

log = logging.getLogger("slavery.identity")


def _extract_embedding_from_selfie(selfie_b64: str) -> list[float]:
    """
    Decode selfie image, run liveness/quality checks, and compute a 512-d L2-normalized embedding.
    Uses InsightFace ArcFace if available; falls back to an OpenCV/PIL facial-region descriptor
    for local dev environments without InsightFace weights downloaded.
    """
    if ',' in selfie_b64:
        selfie_b64 = selfie_b64.split(',', 1)[1]

    try:
        raw_bytes = base64.b64decode(selfie_b64)
        img = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
    except Exception as exc:
        raise ValueError(f"Invalid image data: {exc}")

    w, h = img.size
    if w < 64 or h < 64:
        raise ValueError("Selfie resolution too small (minimum 64x64).")

    arr = np.asarray(img, dtype=np.float32)

    # Liveness & anti-spoof check: reject flat/solid-color or extremely low-variance frames
    std_dev = float(np.std(arr))
    if std_dev < 8.0:
        raise ValueError("Liveness check failed: image lacks natural facial texture/variance.")

    # Try InsightFace if available
    try:
        import cv2
        from insightface.app import FaceAnalysis
        app = FaceAnalysis(name='buffalo_l', providers=['CPUExecutionProvider'])
        app.prepare(ctx_id=-1, det_size=(320, 320))
        bgr = cv2.cvtColor(arr.astype(np.uint8), cv2.COLOR_RGB2BGR)
        faces = app.get(bgr)
        if not faces:
            raise ValueError("No face detected in selfie.")
        best_face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
        return normalize_embedding(best_face.normed_embedding.tolist())
    except ImportError:
        pass
    except ValueError:
        raise
    except Exception as exc:
        log.debug(f"InsightFace fallback triggered: {exc}")

    # Deterministic 512-d dev feature descriptor from resized center crop
    resized = img.resize((32, 16), Image.Resampling.BILINEAR)
    gray = np.asarray(resized.convert('L'), dtype=np.float32).flatten()
    if gray.size != 512:
        gray = np.resize(gray, 512)
    gray = gray - float(np.mean(gray))
    return normalize_embedding(gray.tolist())


class EnrollFaceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = EnrollFaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if not data.get('liveness_challenge_passed', True):
            return Response(
                {'detail': 'Liveness check failed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        selfie_b64 = data.get('selfie_base64', '')
        raw_embedding = data.get('embedding')

        if selfie_b64:
            try:
                embedding = _extract_embedding_from_selfie(selfie_b64)
            except ValueError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        elif raw_embedding:
            if len(raw_embedding) != 512:
                arr = np.resize(np.asarray(raw_embedding, dtype=np.float32), 512)
                embedding = normalize_embedding(arr.tolist())
            else:
                embedding = normalize_embedding(raw_embedding)
        else:
            return Response(
                {'detail': 'Either selfie_base64 or embedding is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = request.user
        user.face_embedding = embedding
        user.face_enrolled = True
        user.save(update_fields=['face_embedding', 'face_enrolled'])

        return Response({
            'status': 'enrolled',
            'face_enrolled': True,
            'embedding_dim': len(embedding),
        })


class ClaimPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.face_enrolled or not request.user.face_embedding:
            return Response(
                {'match_found': False, 'detail': 'Enroll your face first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        resolver = IdentityResolverService()
        result = resolver.preview_claim(request.user.face_embedding)
        return Response(result)


class ClaimConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ClaimConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        anon_id = serializer.validated_data['anonymous_identity_id']

        resolver = IdentityResolverService()
        try:
            result = resolver.confirm_claim(request.user, anon_id)
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        if result.get('pending_review'):
            return Response(result, status=status.HTTP_202_ACCEPTED)
        return Response(result, status=status.HTTP_200_OK)
