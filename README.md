# Real-Time Distributed Human Activity Recognition (HAR) CCTV Monitoring System

[![Django](https://img.shields.io/badge/Backend-Django_6.x_%2B_DRF_%2B_Channels-092E20?logo=django)](https://www.djangoproject.com/)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js_15_%2B_React_19_%2B_Tailwind-000000?logo=next.js)](https://nextjs.org/)
[![Flutter](https://img.shields.io/badge/Mobile-Flutter_3.x_%2B_Material_3-02569B?logo=flutter)](https://flutter.dev/)
[![YOLOv8](https://img.shields.io/badge/Inference-YOLOv8n_%2B_OpenVINO-FF6F00?logo=intel)](https://github.com/ultralytics/ultralytics)

A scalable, high-performance distributed CCTV monitoring system designed for real-time multi-stream Human Activity detection (Walking, Sitting, Standing, Running, Fighting). Edge nodes run CPU-optimized OpenVINO YOLOv8 inference and stream telemetry to a central **Django REST Framework & Channels** backend, serving both a **Next.js 15 Web Dashboard** and a **Flutter Mobile Application**.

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
                                                     │  - Watchdog & In-Memory MJPEG Cache │
                                                     │  - OpenAPI / Swagger (/api/docs/)   │
                                                     └──────────────────┬──────────────────┘
                                                                        ▲
                                                         HTTP Ingest /  │ Heartbeat /
                                                         MJPEG Streams  │ Assignment
                                                                        ▼
                                                     ┌─────────────────────────────────────┐
                                                     │        Edge Node (cctv_agent)       │
                                                     │  - Decoders (per RTSP / MP4 stream) │
                                                     │  - YOLOv8n OpenVINO CPU Inference   │
                                                     │  - ByteTrack Person Tracking        │
                                                     │  - Action Classification            │
                                                     │  - Performance Monitor & Reporter   │
                                                     └─────────────────────────────────────┘
```

---

## Folder Structure

```
Distributed_HAR_System/
│
├── backend/                        # Central Django 6.x + DRF + Channels Backend
│   ├── manage.py                   # Django CLI
│   ├── Dockerfile                  # Production container definition
│   ├── config/                     # Settings & routing package
│   │   ├── settings/               # base.py, development.py, production.py
│   │   ├── asgi.py                 # ASGI entrypoint (Channels WebSockets)
│   │   ├── wsgi.py                 # WSGI entrypoint
│   │   └── urls.py                 # Root URLs (/api/v1/ and legacy aliases)
│   ├── apps/
│   │   ├── core/                   # Shared state, watchdog, in-memory MJPEG cache
│   │   ├── nodes/                  # Edge node registration, heartbeats & telemetry
│   │   ├── streams/                # Stream pool, assignments, MJPEG streaming proxy
│   │   ├── detections/             # Frame & detection metadata ingest
│   │   └── alerts/                 # Smart threshold alerts & 60s activity summaries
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
│   ├── detector.py                 # YOLOv8 + OpenVINO inference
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
├── src/                            # Models and sample videos
│   ├── models/yolov8n_openvino_model/
│   └── videos/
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
The node auto-registers with the Django backend, downloads stream assignments, runs CPU-optimized YOLOv8 inference, and streams live annotated frames.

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
| `GET` | `/api/v1/alerts/live/` | List active real-time alerts | Next.js, Flutter |
| `POST` | `/api/v1/alerts/clear/` | Clear active alerts | Next.js, Flutter |
| `WS` | `/ws/dashboard/` | Real-time WebSocket event channel | Next.js, Flutter |

---

## Benchmark Results

Tests run on a **10-core CPU** with **3 concurrent streams**, using **YOLOv8n OpenVINO (CPU, LATENCY mode, batch=1)**:

| Pipeline | Frames | FPS | Model Avg | Model P95 | E2E Avg | E2E P95 |
|---|---|---|---|---|---|---|
| Stream 1 | 2,157 | **23.88** | 8.66 ms | 9.32 ms | 22.94 ms | 37.11 ms |
| Stream 2 | 2,157 | **23.89** | 8.61 ms | 9.23 ms | 23.48 ms | 38.11 ms |
| Stream 3 | 2,137 | **23.67** | 8.58 ms | 9.22 ms | 22.95 ms | 37.70 ms |

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
