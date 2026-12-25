# AI Gateway — API Reference

Base URL: `http://<host>:8000`
Authentication: `Authorization: Bearer <jwt>` (except `/auth/login`, `/auth/register`, `/health`, `/ping`)

---

## Auth

| Method | Path | Body | Description |
|--------|------|------|-------------|
| POST | `/auth/register` | `{username, password}` | Register new user |
| POST | `/auth/login` | `{username, password}` | Login (JSON) — returns JWT |
| POST | `/auth/login/form` | form-urlencoded | OAuth2-style login |
| GET  | `/auth/me` | — | Current user info |

## Cameras

| Method | Path | Description |
|--------|------|-------------|
| GET    | `/cameras/` | List all cameras |
| POST   | `/cameras/` | Create camera |
| GET    | `/cameras/{id}` | Get one |
| PUT    | `/cameras/{id}` | Update |
| DELETE | `/cameras/{id}` | Delete |
| GET    | `/cameras/{id}/snapshot` | JPEG snapshot via ffmpeg |

## Camera Config (lines + zones)

| Method | Path | Body | Description |
|--------|------|------|-------------|
| GET | `/camera-config/{camera_id}` | — | Get config (returns flat fields) |
| PUT | `/camera-config/{camera_id}` | `{lines, zones, max_occupancy, …}` | Save config |

`zones` format: `[{"points": [{x,y},…], "restricted": bool, "name": "Zone 1"}]`

## Occupancy

| Method | Path | Description |
|--------|------|-------------|
| GET    | `/occupancy/` | All cameras live counts |
| GET    | `/occupancy/{camera_id}` | Single camera |
| GET    | `/occupancy-alerts/?resolved=false` | Active occupancy breaches |
| POST   | `/occupancy-alerts/{id}/resolve` | Mark resolved |

## Zone Alerts (restricted zones)

| Method | Path | Description |
|--------|------|-------------|
| GET    | `/zone-alerts/?resolved=false` | Active intrusions |
| POST   | `/zone-alerts/{id}/resolve` | Mark resolved |
| DELETE | `/zone-alerts/{id}` | Delete |

Auto-fires when an `ai_event` arrives whose code contains `ZONE`/`INTRUSION`/`RESTRICTED` for a camera with at least one restricted zone configured.

## Schedule Restrictions

| Method | Path | Description |
|--------|------|-------------|
| GET/POST/PUT/DELETE | `/schedule-configs/` | CRUD time-window restrictions |
| GET    | `/schedule-alerts/?resolved=false` | Active schedule alerts |
| POST   | `/schedule-alerts/{id}/resolve` | Mark resolved |

`ScheduleConfig` body:
```json
{
  "name": "Night Restriction",
  "start_time": "21:00",
  "end_time": "07:00",
  "days": [0,1,2,3,4,5,6],
  "camera_ids": [],
  "enabled": true
}
```
Empty `camera_ids` = all cameras. Days: 0=Mon … 6=Sun. Overnight windows (start > end) supported.

## AI Events

| Method | Path | Description |
|--------|------|-------------|
| POST   | `/ai-events-transactions/` | Push event (triggers zone + schedule alert checks) |
| GET    | `/ai-events-transactions/` | List events |
| GET    | `/ai-events-transactions/summary` | IN/OUT counts |
| GET    | `/ai-events-transactions/{event_id}` | Single event |

## AI Services / Mappings

- `/ai-services/` — list/create/update/delete AI services
- `/ai-camera-mappings/` — bind cameras to AI services
- `/ai-event-mappings/` — define which event codes each AI service emits

## AI Inference

| Method | Path | Description |
|--------|------|-------------|
| GET | `/ai-inference/status` | Local ONNX model path, load state, thresholds |
| POST | `/ai-inference/detect` | Upload an image and run object detection |

`POST /ai-inference/detect` accepts `multipart/form-data` with an `image` file.
Optional query params: `confidence=0.25`, repeated `class_ids=0&class_ids=2`.

## Panels & Cloud

- `/panels/` — gateway hardware metadata
- `/cloud-integrations/` — MQTT/HTTPS push endpoints

## System

- `GET /health` — CPU, RAM, disk, temp (psutil)
- `GET /ping` — liveness probe
