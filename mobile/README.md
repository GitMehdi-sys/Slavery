# CCTV & HAR Command Mobile — Flutter Application

Cross-platform mobile client for the Distributed CCTV Human Activity Recognition System, built with **Flutter 3.x+** and **Material 3**.

---

## Features

- **Multi-Stream Live Monitoring**: View live annotated MJPEG camera streams directly on Android and iOS.
- **Node Health Telemetry**: Live CPU, RAM, and FPS telemetry for all registered edge worker nodes.
- **Smart Push Alerts**: View real-time critical, warning, and summary alerts with load balancing suggestions.
- **Stream Pool Controls**: Add new RTSP streams or video paths and assign them to edge nodes remotely.
- **Dark-Themed Command Aesthetic**: High-contrast, responsive UI tailored for surveillance operators.

---

## Directory Structure

```
mobile/
├── lib/
│   ├── core/
│   │   ├── api/
│   │   │   └── api_client.dart       # Dio HTTP client for Django REST API
│   │   └── models/
│   │       ├── edge_node.dart        # Edge node model
│   │       ├── alert_model.dart      # Alert item model
│   │       └── stream_model.dart     # Stream stats model
│   └── main.dart                     # 4-Tab Command Center navigation app
├── pubspec.yaml                      # Flutter dependencies (Dio, BLoC, etc.)
└── README.md
```

---

## Getting Started

### 1. Prerequisites
- [Flutter SDK](https://flutter.dev/docs/get-started/install) >= 3.24.0
- Android Studio / Xcode for emulators and physical devices

### 2. Install Packages
```bash
cd mobile
flutter pub get
```

### 3. Connect to Backend
By default, `ApiClient.baseUrl` in `lib/core/api/api_client.dart` is configured to:
- `http://10.0.2.2:8000` for Android Emulator (maps to host `localhost:8000`)
- For physical Android/iOS devices on your local Wi-Fi, change `baseUrl` to your machine's LAN IP:
  ```dart
  ApiClient.baseUrl = 'http://192.168.1.100:8000';
  ```

### 4. Run App
```bash
flutter run
```

---

## Integration with Django Backend

| Feature | Django Endpoint | Flutter Client |
|---|---|---|
| Full System Stats | `GET /api/v1/stats/` | `ApiClient().getStats()` |
| Edge Nodes List | `GET /api/v1/nodes/` | `ApiClient().getNodes()` |
| Live Stream Video | `GET /api/v1/streams/<nid>/<sid>/mjpeg/` | `Image.network(mjpegUrl)` |
| Live Alerts List | `GET /api/v1/alerts/live/` | `ApiClient().getAlerts()` |
| Add Stream | `POST /api/v1/streams/add/` | `ApiClient().addStream(url)` |
| Clear Alerts | `POST /api/v1/alerts/clear/` | `ApiClient().clearAlerts()` |
