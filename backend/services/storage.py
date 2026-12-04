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

PRIVATE_EVIDENCE_TYPES = {
    'image/jpeg': '.jpg',
    'image/png': '.png',
    'video/mp4': '.mp4',
    'video/webm': '.webm',
}
PRIVATE_EVIDENCE_SIGNATURES = {
    'image/jpeg': lambda data: data.startswith(b'\xff\xd8\xff'),
    'image/png': lambda data: data.startswith(b'\x89PNG\r\n\x1a\n'),
    'video/mp4': lambda data: len(data) >= 8 and data[4:8] == b'ftyp',
    'video/webm': lambda data: data.startswith(b'\x1a\x45\xdf\xa3'),
}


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


def save_private_evidence(raw_bytes: bytes, content_type: str) -> str:
    """Persist a validated image/video evidence object under a generated private key."""
    mime_type = content_type.split(';', 1)[0].strip().lower()
    extension = PRIVATE_EVIDENCE_TYPES.get(mime_type)
    if extension is None:
        raise ValueError('Evidence must be JPEG, PNG, MP4, or WebM.')
    if not raw_bytes:
        raise ValueError('Evidence body is empty.')
    if not PRIVATE_EVIDENCE_SIGNATURES[mime_type](raw_bytes):
        raise ValueError('Evidence bytes do not match the declared media type.')
    key = f"evidence/{time.strftime('%Y/%m/%d')}/{uuid.uuid4().hex}{extension}"
    if _use_s3():
        try:
            _s3_client().put_object(
                Bucket=settings.AWS_STORAGE_BUCKET_NAME,
                Key=key,
                Body=raw_bytes,
                ContentType=mime_type,
                ACL='private',
            )
            return key
        except Exception:
            log.exception('Private evidence upload to object storage failed; using local private storage fallback')
    local_path = Path(settings.MEDIA_ROOT) / 'private_snapshots' / key
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_bytes(raw_bytes)
    return key


def sign_local_snapshot_key(snapshot_key: str, expires_at: int) -> str:
    secret = settings.SECRET_KEY.encode('utf-8')
    msg = f"{snapshot_key}:{expires_at}".encode('utf-8')
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def private_evidence_exists(key: str) -> bool:
    if not key or not (key.startswith('snapshots/') or key.startswith('evidence/')):
        return False
    if _use_s3():
        try:
            _s3_client().head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key)
            return True
        except Exception:
            log.info('Evidence key was not found in object storage; checking local private storage.')
    base_dir = (Path(settings.MEDIA_ROOT) / 'private_snapshots').resolve()
    target = (base_dir / key).resolve()
    return base_dir in target.parents and target.is_file()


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
    if not snapshot_key or not (snapshot_key.startswith('snapshots/') or snapshot_key.startswith('evidence/')):
        return None

    ttl = ttl_seconds or getattr(settings, 'AWS_QUERYSTRING_EXPIRE', 300)

    if _use_s3():
        try:
            client = _s3_client()
            client.head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=snapshot_key)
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

    base_dir = (Path(settings.MEDIA_ROOT) / 'private_snapshots').resolve()
    target = (base_dir / snapshot_key).resolve()
    if base_dir not in target.parents or not target.is_file():
        return None
    exp = int(time.time()) + int(ttl)
    sig = sign_local_snapshot_key(snapshot_key, exp)
    from urllib.parse import quote
    return f"/api/v1/karma/snapshots/?key={quote(snapshot_key)}&exp={exp}&sig={sig}"
