# Place-Based Civic Conduct and Karma Monitoring System

[![Django](https://img.shields.io/badge/Backend-Django_6.x_%2B_DRF_%2B_Channels-092E20?logo=django)](https://www.djangoproject.com/)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js_15_%2B_React_19_%2B_Tailwind-000000?logo=next.js)](https://nextjs.org/)
[![Flutter](https://img.shields.io/badge/Mobile-Flutter_3.x_%2B_Material_3-02569B?logo=flutter)](https://flutter.dev/)
[![YOLO11](https://img.shields.io/badge/Inference-YOLO11n_%2B_OpenVINO-FF6F00?logo=intel)](https://github.com/ultralytics/ultralytics)

A place-based civic conduct and karma platform. YOLO11 detects people and objects at edge nodes. Django stores place rules and temporal event records, then requires human review before an approved event can affect karma. The edge action classifier is only a movement heuristic; it does not yet recognize site-specific conduct.

---

## Architecture Overview

```
                                      ┌─────────────────────────────────────┐
                                      │         Next.js 15 Frontend         │
                                      │  (Web Dashboard: React 19/Tailwind) │
                                      └──────────────────┬──────────────────┘
                                                         │ HTTP REST / WebSocket
                                                         ▼
┌─────────────────────────────────┐   HTTP / WS      ┌─────────────────────────────────────┐
│       Flutter Mobile App        │◀────────────────▶│     Central Server (Django 6.x)     │
│ (Android / iOS Command Center)  │                  │  - Django REST Framework (DRF)      │
└─────────────────────────────────┘                  │  - Django Channels (ASGI/WebSocket) │
                                                     │  - Domain apps (MVC-style boundaries)│
                                                     │  - Celery event consumers / Channels │
                                                     │  - OpenAPI / Swagger (/api/docs/)   │
                                                     └──────────────────┬──────────────────┘
                                                                        ▲
                                                         HTTP Ingest /  │ Heartbeat /
                                                         MJPEG Streams  │ Assignment
                                                                        ▼
                                                     ┌─────────────────────────────────────┐
                                                     │        Edge Node (cctv_agent)       │
                                                     │  - Decoders (per RTSP / MP4 stream) │
                                                     │  - YOLO11n OpenVINO CPU Inference   │
                                                     │  - ByteTrack Person Tracking        │
                                                     │  - Action Classification            │
                                                     │  - Performance Monitor & Reporter   │
                                                     └─────────────────────────────────────┘
```

## Place policy, conduct review, and access

Site configuration (places, camera zones, schedules, grace periods, and conduct policies) is exposed at `/api/v1/policies/`. Punctuality uses attendance check-ins joined to schedules, never a frame. Edge detections are pending review and do not directly change karma. SuperAdmins use the Next.js `/admin/review` page to view signed private evidence, review findings, and resolve appeals. Review, appeal, and event audit endpoints are described in [docs/CONDUCT_EVENT_PIPELINE.md](docs/CONDUCT_EVENT_PIPELINE.md); endpoint access and HMAC setup are in [docs/API_ACCESS.md](docs/API_ACCESS.md).

SuperAdmins can upload an image or video at `/admin/test-detection` to inspect the checked-in YOLO11 general person/object detector. Uploaded media is processed temporarily and is not saved as an event. This test does not classify conduct, assign ratings, or identify people. Tracking and site-specific conduct models are unavailable. See the [upload limits, Docker smoke test and temporal proposal contract](docs/CONDUCT_EVENT_PIPELINE.md#upload-preview-and-temporal-model-boundary).

The [offline experiments](training/README.md) use public MEVA footage to classify everyday actions, including picking up and setting down objects. Those actions alone cannot establish waste dumping. The upload preview still uses YOLO11 for object detection only. The separate dumping benchmark awaits authorized footage.

---

## Folder Structure

```
Distributed_HAR_System/
│
├── backend/                        # Django application, organized by domain
│   ├── manage.py                   # Django CLI
│   ├── Dockerfile                  # Production container definition
│   ├── config/                     # Settings & routing package
│   │   ├── settings/               # base.py, development.py, production.py
│   │   ├── asgi.py                 # ASGI entrypoint (Channels WebSockets)
│   │   ├── wsgi.py                 # WSGI entrypoint
│   │   └── urls.py                 # Root URLs (/api/v1/ and legacy aliases)
│   ├── apps/
│   │   ├── nodes/                  # Node registration and signed event ingress
│   │   ├── streams/                # Stream pool, assignments and MJPEG proxy
│   │   ├── detections/             # Detection persistence and queries
│   │   ├── policies/               # Places, zones, schedules, attendance, conduct rules
│   │   ├── identity/               # Identity resolution domain
│   │   ├── karma/                  # Rules and scoring domain
│   │   ├── gamification/           # Achievement domain
│   │   └── alerts/                 # Alert domain
│   ├── tasks/                      # Celery event consumers and scheduled jobs
│   ├── services/                   # Domain operations
│   └── requirements/               # base.txt, development.txt, production.txt
│
├── frontend/                       # Next.js 15 Web Application
│   ├── src/
│   │   ├── app/                    # App Router (page.tsx, layout.tsx, globals.css)
│   │   └── lib/                    # api.ts (DRF client), types.ts, websocket.ts
│   ├── package.json                # Next.js 15, React 19, Tailwind CSS
│   └── README.md                   # Web setup instructions
│
├── mobile/                         # Flutter Mobile Application
│   ├── lib/
│   │   ├── core/                   # api_client.dart (Dio), models (EdgeNode, Alert)
│   │   └── main.dart               # 4-Tab Command Center (Overview, Feeds, Nodes, Alerts)
│   ├── pubspec.yaml                # Flutter dependencies
│   └── README.md                   # Mobile setup instructions
│
├── cctv_agent/                     # Edge Node Processing Package
│   ├── main.py                     # Pipeline orchestrator
│   ├── detector.py                 # YOLO11 + OpenVINO inference
│   ├── worker.py                   # Decoders and shared-memory workers
│   ├── reporter.py                 # HTTP reporter to Central Server
│   ├── monitor.py                  # System CPU/RAM monitor
│   ├── action_classifier.py        # Movement-based HAR classifier
│   └── requirements.txt            # Edge dependencies
│
├── central/                        # Backward-compatibility runner
│   ├── server.py                   # Launches Django server
│   ├── dashboard.html              # Embedded fallback dashboard
│   └── requirements.txt
│
├── configs/                        # YAML configurations
│   ├── central_config.yaml
│   └── edge_config.yaml
│
├── src/models/                     # Active YOLO11 model and OpenVINO export
│   ├── yolo11n.pt
│   └── yolo11n_openvino_model/
├── training/                       # Conduct-event requirements and data plan
├── docs/                           # Architecture and service boundaries
│
├── docker-compose.yml              # Multi-container orchestration (Backend + Postgres + Redis)
├── requirements.txt                # Unified project dependencies
└── README.md
```

---

## Installation & Quick Start

### 1. Prerequisites
- Python >= 3.10
- Node.js >= 18.0 (for Next.js frontend)
- Flutter SDK >= 3.24.0 (for Flutter mobile app)

### 2. Central Server (Django Backend)

```bash
# 1. Install dependencies
pip install -r backend/requirements/development.txt

# 2. Run migrations
cd backend
python manage.py migrate

# 3. Start server (Supports HTTP REST + WebSockets on port 8000)
python manage.py runserver 0.0.0.0:8000
# Or launch with Daphne directly:
# daphne -b 0.0.0.0 -p 8000 config.asgi:application
```

- **OpenAPI / Swagger Docs**: [http://localhost:8000/api/docs/](http://localhost:8000/api/docs/)
- **WebSocket Endpoint**: `ws://localhost:8000/ws/dashboard/`
- **Django Admin**: [http://localhost:8000/admin/](http://localhost:8000/admin/)
- **Embedded Dashboard**: [http://localhost:8000/dashboard/](http://localhost:8000/dashboard/)

### 3. Web Dashboard (Next.js 15)

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) to view the live Next.js Command Center.

### 4. Mobile App (Flutter)

```bash
cd mobile
flutter pub get
flutter run
```

### 5. Edge CCTV Agent (Inference Nodes)

Run on any machine or edge camera node:
```bash
pip install -r cctv_agent/requirements.txt
python -m cctv_agent --server 127.0.0.1:8000
```
The node auto-registers with the Django backend, downloads stream assignments, runs CPU-optimized YOLO11 inference, and streams live annotated frames.

## Application boundaries and event flow

The backend is currently a **modular monolith**, not a set of independently deployed microservices. Django apps own domain models and API views (MVC-style organization); services contain domain operations. The edge node posts signed event batches to `nodes/events/batch/`. The ingress view validates the request and enqueues `resolve_identity_and_score` in Celery. That consumer persists a detection, optionally resolves an identity, applies the configured scoring rule, and emits WebSocket notifications. Redis is the Celery broker and Channels layer.

This provides asynchronous event processing while keeping the current shared database and deployment. To split into independently deployable microservices, first define versioned event contracts and ownership for detection, identity, scoring, and notification data, then give each service its own deployment and persistence boundary. See `docs/architecture.md` for the flow and migration sequence.

## Detection quality

The checked-in YOLO11n model is a general person/object detector. It is not trained to recognize this place's rules. The current movement heuristic does not establish cleaning, littering, helping, theft, or punctuality. See [`training/README.md`](training/README.md) for the actual missing components before conduct scoring can work.

---

## API Documentation

The Django backend exposes full RESTful endpoints with automatic OpenAPI 3.0 schemas:

| Method | Endpoint | Description | Consumer |
|---|---|---|---|
| `GET` | `/api/v1/stats/` | System stats, FPS, telemetry, detection counts | Next.js, Flutter |
| `GET` | `/api/v1/nodes/` | List all registered edge nodes & health | Next.js, Flutter |
| `POST` | `/api/v1/nodes/register/` | Register an edge node | `cctv_agent` |
| `POST` | `/api/v1/nodes/heartbeat/` | Heartbeat & CPU/RAM metrics | `cctv_agent` |
| `GET` | `/api/v1/nodes/assignment/` | Get assigned streams for a node | `cctv_agent` |
| `GET` | `/api/v1/streams/pool/` | List all streams in the pool | Next.js, Flutter |
| `POST` | `/api/v1/streams/add/` | Add video stream or RTSP URL | Next.js, Flutter |
| `POST` | `/api/v1/streams/assign/` | Assign stream to node | Next.js, Flutter |
| `POST` | `/api/v1/streams/remove/` | Remove stream from pool | Next.js, Flutter |
| `GET` | `/api/v1/streams/<nid>/<sid>/mjpeg/` | Live MJPEG video stream proxy | Next.js, Flutter |
| `POST` | `/api/v1/detections/frame/` | Ingest raw JPEG frames | `cctv_agent` |
| `POST` | `/api/v1/detections/detections/` | Ingest detection metadata & actions | `cctv_agent` |
| `POST` | `/api/v1/detections/test-upload/` | Admin-only, temporary image/video person/object detection test | Next.js |
| `GET` | `/api/v1/alerts/live/` | List active real-time alerts | Next.js, Flutter |
| `POST` | `/api/v1/alerts/clear/` | Clear active alerts | Next.js, Flutter |
| `WS` | `/ws/dashboard/` | Real-time WebSocket event channel | Next.js, Flutter |

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
