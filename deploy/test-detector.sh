#!/usr/bin/env bash
# Disposable SQLite + Daphne + Nginx smoke test. No host ports or external media.
set -euo pipefail
cd "$(dirname "$0")/.."
image=slavery-detector:smoke
docker build -t "$image" backend
network="detector-test-$$"
backend="detector-backend-$$"
proxy="detector-proxy-$$"
docker network create "$network" >/dev/null
cleanup() {
    docker rm -f "$proxy" "$backend" >/dev/null 2>&1 || true
    docker network rm "$network" >/dev/null
}
trap cleanup EXIT
docker run -d --name "$backend" --network "$network" --network-alias backend \
    -e DJANGO_SETTINGS_MODULE=config.settings.production \
    -e DJANGO_SECRET_KEY="$(openssl rand -hex 32)" -e NODE_HMAC_SECRET="$(openssl rand -hex 32)" \
    -e UPLOAD_DETECTOR_MODEL=/models/yolo11n.pt \
    -v "$PWD/src/models/yolo11n.pt:/models/yolo11n.pt:ro" "$image" >/dev/null
docker exec "$backend" python manage.py migrate --noinput >/dev/null
docker run -d --name "$proxy" --network "$network" --network-alias proxy \
    -v "$PWD/deploy/detector.nginx.conf:/etc/nginx/detector.conf:ro" nginx:alpine \
    sh -c 'echo "server { listen 80; include /etc/nginx/detector.conf; }" >/etc/nginx/conf.d/default.conf && exec nginx -g "daemon off;"' >/dev/null
trap 'docker logs "$backend" >&2' ERR
docker exec -i "$backend" python - <<'PY'
import tempfile
import cv2
import django
import numpy as np
import requests
django.setup()
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import AccessToken

user = get_user_model().objects.create(username='smoke', gamertag='smoke', is_superadmin=True)
headers = {'Authorization': f'Bearer {AccessToken.for_user(user)}'}
url = 'http://proxy/api/v1/detections/test-upload/'

def upload(data, mime, expected):
    response = requests.post(url, files={'media': ('test', data, mime)}, headers=headers, timeout=120)
    print(mime, len(data), response.status_code, response.text[:180])
    assert response.status_code == expected
    if expected == 200:
        result = response.json()
        assert result['frames'] and (result['width'], result['height']) == (120, 160)

frame = np.zeros((160, 120, 3), dtype=np.uint8)
png = cv2.imencode('.png', frame)[1].tobytes()
upload(png.ljust(32 * 1024**2, b'\0'), 'image/png', 200)
upload(png.ljust(32 * 1024**2 + 1, b'\0'), 'image/png', 413)
upload(png.ljust(34 * 1024**2, b'\0'), 'image/png', 413)
with tempfile.NamedTemporaryFile(suffix='.mp4') as video:
    writer = cv2.VideoWriter(video.name, cv2.VideoWriter_fourcc(*'mp4v'), 10, (120, 160))
    for _ in range(15):
        writer.write(frame)
    writer.release()
    upload(video.read(), 'video/mp4', 200)
PY
