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

## Upload preview and temporal model boundary

The SuperAdmin preview at `/admin/test-detection` sends one multipart `media` file to `POST /api/v1/detections/test-upload/`. It returns COCO object names, confidence and pixel boxes in decoded display coordinates `[left, top, right, bottom]`. Each timestamp is in milliseconds from media start. The browser selects the nearest sampled frame and fits the boxes to the intrinsic video rectangle. A sample can have zero boxes. Independent frames provide no persistent actor track, action classification, ratings (including −1 and −2), identity or names. Uploaded files are temporary. No preview writes to the review queue.

### Deployment and verification

- Django defaults to `src/models/yolo11n.pt` relative to the project. Set `UPLOAD_DETECTOR_MODEL` to an absolute trusted local weights path to override it. Compose binds the host file `UPLOAD_DETECTOR_WEIGHTS` (default `./src/models/yolo11n.pt`) read-only at `/models/yolo11n.pt`. Restart workers when changing weights. The web image installs CPU PyTorch and the runtime libraries needed by OpenCV.
- Allow 32 MiB (33,554,432 bytes) for the file and 34 MiB for the entire multipart body, including fields. Include [the Nginx location](../deploy/detector.nginx.conf) in the API server block and set any upstream ingress limits to the same 34 MiB. Compose exposes Daphne directly. In production, restrict direct access and buffer requests at the proxy so even chunked uploads are bounded before ASGI spools them.
- JPEG, still PNG and still WebP use header dimensions before pixel decode. MP4 accepts H.264 or MPEG-4 and WebM accepts VP8 or VP9. Browser playback support varies. Media is limited to 8,192 pixels per side and 16 million pixels in total. Video sampling uses at most 60 frames. Each process admits one CPU job with no waiting queue. Scale worker count against available memory.
- Expect 400 for malformed media, 415 for incompatible formats/codecs, 413 for size, 429 with `Retry-After` for a busy detector and 503 for unavailable inference. Authentication requires a SuperAdmin.
- From the repository root run `./deploy/test-detector.sh`. It builds the backend, starts disposable production-settings Daphne and Nginx containers with SQLite, creates a temporary SuperAdmin JWT and verifies real YOLO inference on generated PNG and MP4 files plus both body limits. It publishes no ports. Run backend tests with `cd backend && python manage.py test`.

### Future temporal proposal contract

This is a design constraint for a future adapter. The current clip classifier has no actor association or event boundaries. Neither uploading a file nor loading an R3D-18 checkpoint enables this integration.

| Input required before routing | Review representation and validation |
| --- | --- |
| Source and provenance | Stable UUID `event_id` across retries, `node_id`, `stream_id`, versioned `temporal_model` including the checkpoint digest and a recorded threshold/calibration version. |
| Time | Convert source presentation times using an authenticated UTC recording anchor. Carry timezone-aware `event_start` and `event_end` within the evidence clip, with start before end. Store the first alarm instant separately in `timestamp`. A classifier window alone cannot establish when an event started or ended. |
| Action and uncertainty | Keep the full probability vector, chosen threshold and uncertainty reason in the proposal audit record. Only a calibrated, site-validated mapping may populate `action_detected` and finite `confidence` in [0, 1]. No direct mapping exists from either dumping subtype to a policy violation. No event produces no proposal. Low confidence, ambiguous context or missing inputs require abstention. |
| Actor and evidence | Require a stable nonnegative clip-local `track_id`, `bbox`, time-indexed `object_tracks` for relevant objects, and a private, retrievable `evidence_clip_key` covering the interval. Ambiguous association must abstain. Omit face embeddings, names and identity links. |
| Review | Only after approval of the adapter and site policy, send complete proposals through signed batch ingest. Keep `DetectionLog.review_status` pending with evidence and audit history in the existing review queue. Require human review before any downstream decision. The adapter has no permission to assign points, identify people or alter access. |

The current batch serializer does not carry a probability vector or calibration audit. Extend and test that persistence before enabling the adapter. Reviewers must be able to inspect uncertainty, dismiss a proposal and trace its evidence and model version.
