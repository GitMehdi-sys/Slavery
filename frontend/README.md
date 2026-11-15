# CCTV & HAR Command Center — Next.js 15 Frontend

Modern real-time Human Activity Recognition & CCTV surveillance web client built with **Next.js 15 (App Router)**, **TypeScript**, and **Tailwind CSS**.

---

## Features

- **Real-Time Video Feeds**: Displays live annotated multi-stream video feeds over MJPEG streaming proxy.
- **WebSocket Live Telemetry**: Connects to Django Channels (`ws://localhost:8000/ws/dashboard/`) for instant alerts, node status updates, and FPS metrics.
- **Distributed Edge Node Management**: Real-time CPU, RAM, and FPS telemetry per edge node.
- **Stream Pool Orchestration**: Add, remove, and auto-assign camera streams to edge worker nodes.
- **Smart Alerts Panel**: Live severity-coded alerts with auto-cooldowns and load-balancing suggestions.

---

## Directory Structure

```
frontend/
├── src/
│   ├── app/
│   │   ├── globals.css          # Cyberpunk/command-center Tailwind styles
│   │   ├── layout.tsx           # Dark-mode root layout
│   │   └── page.tsx             # Interactive Command Center dashboard
│   ├── lib/
│   │   ├── api.ts               # Typed fetch client for Django REST API
│   │   ├── types.ts             # TypeScript interfaces matching Django serializers
│   │   └── websocket.ts         # Resilient auto-reconnecting WebSocket hook
├── package.json                 # Next.js 15, React 19, Lucide, Tailwind
├── tailwind.config.ts           # Command center theme colors & fonts
└── tsconfig.json                # Strict TypeScript configuration
```

---

## Getting Started

### 1. Install Dependencies
```bash
cd frontend
npm install
```

### 2. Configure Environment
Copy `.env.example` to `.env.local` (default points to Django backend at `http://localhost:8000`):
```bash
cp .env.example .env.local
```

### 3. Run Development Server
```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

---

## Integration with Django Backend

| Feature | Django Endpoint | Next.js Handler |
|---|---|---|
| System Stats | `GET /api/v1/stats/` | `cctvApi.getStats()` |
| Stream Pool | `GET /api/v1/streams/pool/` | `cctvApi.getStreams()` |
| Add Stream | `POST /api/v1/streams/add/` | `cctvApi.addStream(url)` |
| Live Stream | `GET /api/v1/streams/<nid>/<sid>/mjpeg/` | `<img src={mjpegUrl} />` |
| Live Alerts | `GET /api/v1/alerts/live/` | `cctvApi.getAlerts()` |
| WebSockets | `ws://localhost:8000/ws/dashboard/` | `useCctvWebSocket()` |
