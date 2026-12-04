# API access boundaries

| Endpoint group | Access |
|---|---|
| Node directory, alert history and live alerts | Authenticated user JWT/session |
| Stats, stream metadata/CRUD and alert clearing | SuperAdmin |
| Detection history and audit | Authenticated user; detection owner or SuperAdmin |
| Node registration, heartbeat, assignment, frame/detection ingest, event batch ingest | HMAC signed edge request |
| Private image/video evidence ingest | HMAC signed edge request; raw JPEG/PNG/MP4/WebM up to 32 MiB |
| MJPEG feed | 60-second signed URL token issued to an authenticated user |
| Review evidence media | Five-minute signed object URL issued to an authorized event owner or SuperAdmin |
| Place, zone, schedule and conduct policy management | SuperAdmin |
| Attendance check-in | Authenticated user |
| Conduct review and appeal resolution | SuperAdmin |
| User appeal | Authenticated owner of the resolved event |

Edge HMAC input is the UTF-8 bytes of `timestamp + newline + uppercase method + newline + full request target (path plus query) + newline + raw request body`, signed with HMAC-SHA256 and sent as `X-Node-Timestamp` and `X-Node-Signature`. Requests outside the 60-second timestamp window are rejected. Configure the same `NODE_HMAC_SECRET` on each agent and server; production requires a unique secret of at least 32 characters. The current deployment uses one shared key, so production should move to per-node credentials and rotation.

The schema/docs and root discovery endpoints remain public. The older unversioned aliases use the same protected views as the versioned API.
