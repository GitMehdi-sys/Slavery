# Place specific conduct data and model plan

The checked in YOLO11n weights detect general objects. The edge `action` values are movement heuristics. There is no trained model for cleaning, removing an item, stealing, or policy compliance, and this repository contains no authorized conduct footage. Do not treat generated or scraped people photos as training evidence.

## Data to collect

Collect authorized video from the actual camera positions after the place owner has approved the purpose, retention period, access list, and notice/consent process applicable at that site. Use a private data store outside Git. Keep only low-resolution stills for documentation if they are authorized; video sequences are needed to establish actions and context.

For each event, create an annotation record with:

- site, camera, zone, capture session, and permission/retention reference;
- event class and versioned definition, including observable start and end criteria;
- start/end timestamps and the full review window;
- person/actor track IDs and relevant object track IDs across frames;
- normal and hard-negative examples (for example, moving an object to clean, then returning it);
- annotator, uncertainty, reviewer decision, and label history.

Split train/validation/test by recording session and, where possible, by camera. Never put adjacent frames from the same event in multiple splits. Include ordinary behavior, occlusion, lighting changes, empty scenes, and examples where intent cannot be inferred. Do not label ambiguous removal as theft: label the observable event and route it for human review.

## Runtime contract

YOLO11 remains the people/object detector and tracker. A separate temporal event model should consume tracked frame sequences and emit `event_id`, `action_detected`, confidence, event start/end, actor/object tracks, temporal model version, and a private evidence clip key. The backend stores each event as pending review. Model output alone does not award or deduct karma.

Do not claim 100% accuracy. Report per-class precision/recall, false alerts per camera-hour, calibration, and performance by camera/site conditions. A site-specific model is not ready until those metrics meet an agreed threshold on held-out authorized footage.

## Implemented site source

The API exposes authenticated admin-managed places, zones, schedules, and conduct policies at `/api/v1/policies/`. Attendance check-ins are separate records at `/api/v1/policies/attendance/check-in/`; lateness is computed from the associated schedule and grace period, never from an image. Event review and appeal APIs are documented in `docs/CONDUCT_EVENT_PIPELINE.md`.
