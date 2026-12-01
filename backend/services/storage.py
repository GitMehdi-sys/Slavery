import base64
import hashlib
import hmac
import logging
import time
import uuid
from pathlib import Path
from typing import Optional
from django.conf import settings

log = logging.getLogger("slavery.storage")


def _use_s3() -> bool:
    return bool(
        getattr(settings, 'USE_S3_STORAGE', False)
        and getattr(settings, 'AWS_ACCESS_KEY_ID', '')
        and getattr(settings, 'AWS_SECRET_ACCESS_KEY', '')
    )


def _s3_client():
    import boto3
    return boto3.client(
        's3',
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        endpoint_url=getattr(settings, 'AWS_S3_ENDPOINT_URL', None),
    )


def save_snapshot_base64(snapshot_b64: str, prefix: str = 'snapshots') -> str:
    """
    Save a base64-encoded JPEG image to private S3/MinIO or local private storage.
    Returns the object key (never a raw public URL).
    """
    if not snapshot_b64:
        return ''

    if ',' in snapshot_b64:
        snapshot_b64 = snapshot_b64.split(',', 1)[1]

    try:
        raw_bytes = base64.b64decode(snapshot_b64)
    except Exception as e:
        log.warning(f"Invalid snapshot base64: {e}")
        return ''

    key = f"{prefix}/{time.strftime('%Y/%m/%d')}/{uuid.uuid4().hex}.jpg"

    if _use_s3():
        try:
            client = _s3_client()
            client.put_object(
                Bucket=settings.AWS_STORAGE_BUCKET_NAME,
                Key=key,
                Body=raw_bytes,
                ContentType='image/jpeg',
                ACL='private',
            )
            return key
        except Exception as e:
            log.warning(f"S3 snapshot upload failed, falling back to local: {e}")

    local_path = Path(settings.MEDIA_ROOT) / 'private_snapshots' / key
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_bytes(raw_bytes)
    return key


def sign_local_snapshot_key(snapshot_key: str, expires_at: int) -> str:
    secret = settings.SECRET_KEY.encode('utf-8')
    msg = f"{snapshot_key}:{expires_at}".encode('utf-8')
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def verify_local_snapshot_signature(snapshot_key: str, expires_at: int, signature: str) -> bool:
    if time.time() > expires_at:
        return False
    expected = sign_local_snapshot_key(snapshot_key, expires_at)
    return hmac.compare_digest(expected, signature)


def get_signed_snapshot_url(snapshot_key: str, ttl_seconds: Optional[int] = None) -> Optional[str]:
    """
    Return a time-limited (5-minute default) signed URL for accessing a private snapshot.
    Never returns raw S3 URLs.
    """
    if not snapshot_key:
        return None

    ttl = ttl_seconds or getattr(settings, 'AWS_QUERYSTRING_EXPIRE', 300)

    if _use_s3():
        try:
            client = _s3_client()
            return client.generate_presigned_url(
                'get_object',
                Params={
                    'Bucket': settings.AWS_STORAGE_BUCKET_NAME,
                    'Key': snapshot_key,
                },
                ExpiresIn=ttl,
            )
        except Exception as e:
            log.warning(f"Failed to generate S3 presigned URL: {e}")

    exp = int(time.time()) + int(ttl)
    sig = sign_local_snapshot_key(snapshot_key, exp)
    from urllib.parse import quote
    return f"/api/v1/karma/snapshots/?key={quote(snapshot_key)}&exp={exp}&sig={sig}"
