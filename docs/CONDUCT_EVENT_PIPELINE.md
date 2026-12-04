# Conduct policy and event review

## Place configuration

A SuperAdmin manages the site source through `/api/v1/policies/`:

- `places/`: site name and IANA timezone.
- `zones/`: camera (`node_id`, `stream_id`), named zone, and optional normalized polygon.
- `schedules/`: weekdays, local start/end, effective dates, and grace minutes.
- `conduct/`: place/optional zone, action key, point delta, schedule, grace, limits, and review requirement.

Punctuality comes from `POST /api/v1/policies/attendance/check-in/`, containing `place` and `schedule`. The server timestamps the request, joins the check-in to the schedule, and applies its grace period. Camera detections do not create attendance.

## Event lifecycle

1. The edge detector reports people and objects. A temporal event producer can upload one private evidence object with a signed `POST /api/v1/nodes/{node_id}/evidence/` request using `image/jpeg`, `image/png`, `video/mp4`, or `video/webm` as the raw request body. The 32 MiB limit applies. It returns an opaque key to include as `evidence_clip_key` in a signed event batch. Existing base64 snapshots are also saved privately.
2. The async Celery consumer runs five pipeline agents in order: event proposal validation, evidence resolution, identity resolution, place-policy evaluation, and review routing. These are deterministic software stages, not autonomous AI judges. Each records its status in the event audit trace. The current proposal stage validates supplied fields; it does not recognize conduct.
3. The worker persists a `DetectionLog` with `review_status=pending`; it never applies karma.
4. A SuperAdmin reviews events in the Next.js `/admin/review` queue or posts `decision=approved|rejected` and a required reason to `/api/v1/detections/{id}/review/`. Approval is blocked without available evidence. Temporal actions (cleaning, littering, fighting, helping, holding a door, and item removal) additionally require a video clip, event start/end, and actor track; item removal also requires object tracks. A finding changes karma only when the policy agent recorded an applicable place policy.
5. A registered user can appeal their own approved event at `/api/v1/detections/{id}/appeal/`. SuperAdmins review appeals in the second tab of `/admin/review` or resolve them at `/api/v1/detections/appeals/{id}/resolve/`. Reversals create a compensating karma override.
6. `GET /api/v1/detections/{id}/audit/` returns the event review and appeal history.

The reviewer receives five-minute signed media URLs. Local evidence supports HTTP byte ranges for video seeking. S3/MinIO uses private presigned URLs. The signed media URL is a short-lived bearer link; do not paste it into external systems.

Inference has no say in final identity or intent. Current identity resolution can itself be wrong; reviewers need access to the authorized evidence clip before approval. Negative and serious findings remain pending by default. Do not enable automatic review for these classes.

## Still needed

- Authorized site video and reviewed temporal labels; no real dataset/model weights are supplied here.
- A temporal action model and event tracker integrated into the edge reporter.
- Private evidence retention/deletion policy, access logging, and user-facing appeal entry screen.
- Data migration and deployment: run backend migrations before serving the new policy/review endpoints.
