# Architecture and next steps

## Current layout

This repository is a modular monolith with MVC-style Django domain apps. Each app owns its models, serializers, views, and migrations. `backend/services/` holds business operations shared by those apps, while `backend/tasks/` holds asynchronous Celery consumers and scheduled work.

```text
Edge agent
  ├─ REST: frames, telemetry, heartbeats
  └─ signed event batch
       ↓
Nodes API validates signature and enqueues the batch
       ↓ Redis / Celery
resolve_identity_and_score
  ├─ DetectionLog persistence       (detections)
  ├─ optional identity resolution   (identity)
  ├─ configured scoring            (karma)
  └─ WebSocket notifications        (notification service / Channels)
       ↓
Next.js dashboard and Flutter client
```

The WebSocket and HTTP API are delivery adapters. Domain services contain identity matching, karma policy, and notification behavior. This keeps responsibilities visible, but all apps still run in one Django deployment and share one database. That is not yet microservices.

## Microservice extraction sequence

1. Define versioned event schemas for `DetectionObserved`, `IdentityResolved`, and `KarmaAwarded`, including event IDs, timestamps, source IDs, and schema versions.
2. Make event consumers idempotent and add retry/dead-letter handling before splitting deployment units.
3. Assign one data owner to each domain. Begin with the detection/ingest boundary, which has the clearest edge-node contract.
4. Give each extracted service its own API or broker subscriptions, database ownership, health checks, and deployment lifecycle. Keep a compatibility adapter for existing frontend endpoints while migrating.
5. Add contract and integration coverage across event producers and consumers before moving production traffic.

Avoid splitting the current apps into containers while they still depend on the same Django ORM and shared database; that would add network and deployment overhead without independent service boundaries.

## Current model and conduct limits

The committed OpenVINO artifact is COCO-pretrained YOLO11n. The action classifier is a bounding-box movement heuristic and emits only a small set of movement labels. The current pipeline cannot establish punctuality, littering, or respectful behavior reliably. The public conduct code presents place expectations; automated scoring must remain limited to validated events and should be reviewable by a person.

## Model quality workflow

1. Define each target action precisely and collect representative footage with appropriate consent and privacy controls.
2. Label a held-out evaluation set and split it by camera/location and time, so near-identical frames do not appear in both train and evaluation data.
3. Train a model for the actual target classes. COCO person detection alone cannot classify these conduct events.
4. Report per-class precision, recall, confusion matrix, and false alerts per camera-hour. Choose thresholds based on the cost of false accusations as well as missed detections.
5. Run in shadow mode, review errors with operators, then enable only validated events. Retest across lighting, camera angles, crowd sizes, and relevant site conditions after model or camera changes.

100% accuracy cannot be guaranteed for real-world vision. The practical goal is measured, acceptable error rates on the intended cameras and conditions.
