# AGENTS.md — Homelab NMS

## Project goal and current state

Build a lightweight, self-hosted Network Management System for a personal homelab. It should collect real network and system metrics, expose a read-only REST API, retain historical measurements, and display a responsive dashboard on a Samsung phone over the private LAN. This is also a hands-on learning and technical portfolio project: favor understandable code and explain important engineering decisions.

Read `README.md` and inspect the repository before making changes. The physical network has been configured and tested; application implementation is initially pending. Treat the roadmap below as a plan, not proof that a feature already exists. Preserve existing documentation, diagrams, and unrelated user changes. If the repository differs from this file, inspect the actual code and call out material discrepancies rather than guessing.

## Operating rules for Codex

- Work on the requested phase or feature, not the entire roadmap at once. Finish a small, testable increment before moving on. Explain what was built, why, how to run it, how to test it, and what remains.
- Prefer simple, maintainable solutions over premature abstractions, infrastructure, or dependencies. This project should be understandable to its owner, who is learning networking and deployment.
- Read existing files and follow established conventions. Do not replace working code unnecessarily. Do not silently change the stack or architecture.
- Use real measurements only when the equipment is reachable. Clearly label fixtures/demo data and never present invented readings as live data.
- Do not claim that tests passed, devices were reached, or deployment succeeded unless actually verified. Give local verification instructions if the environment cannot access the home LAN.
- Do not modify router/switch settings, Windows firewall, SSH server settings, Task Scheduler, or network interfaces automatically without explicit approval. Provide commands and their effects for the owner to review. Do not commit or push unless requested.
- Keep the README accurate as features are implemented. Document prerequisites, startup commands, limitations, and completed milestones. Avoid over-documenting trivial code.

## Existing homelab

The following is the documented lab layout; actual runtime addresses must be configurable.

| Device ID | Equipment | IPv4 | Connection / role |
|---|---|---|---|
| RTR-01 | NETGEAR R6260 | 192.168.1.1 | Gateway, DHCP, Wi-Fi |
| SW-01 | TP-Link TL-SG108E v6 | 192.168.1.240 | Layer 2 switch; port 1 to router LAN |
| PC-01 | Windows PC | 192.168.1.241 | Switch port 2; development and NMS host |
| NAS-01 | HP laptop running Debian | 192.168.1.242 | Switch port 3; Ethernet interface `eno1`; SSH; future storage |
| DISPLAY-01 | Samsung Android phone | DHCP | Wi-Fi; browser display, not application host |

LAN: `192.168.1.0/24`. Gateway: `192.168.1.1`. Windows and Debian wired DNS: `1.1.1.1`, `1.0.0.1`. The router uplink and PC link were verified at 1 Gbps full duplex. Debian link speed is not yet verified. Ports 4–8 are unused. Debian has approximately 4 GB RAM. The network currently uses a single LAN/default VLAN.

The three manual static IPs are **provisional**: the DHCP pool has not been verified or adjusted. Do not assume ping/ARP proves an address is permanently free. Wired SSH and bidirectional ping were tested; wired SFTP remains to be verified. The switch baseline was backed up. The TL-SG108E lacks standard SNMP monitoring; do not implement SNMP against this switch or assume it has a documented REST API. Automated port-level statistics are deferred pending a reliable supported method.

## Technology stack and architecture

- Development and initial hosting: Windows, VS Code, Git/GitHub.
- Backend: Python 3, FastAPI, Uvicorn; use standard-library facilities where practical.
- Collection: ICMP for reachability/latency, ARP for LAN discovery, psutil for local Windows metrics, Paramiko/SSH for Debian metrics. Scapy/Npcap only when needed for active ARP discovery.
- Frontend: React with Vite; JavaScript by default. Use native CSS or the project's existing styling system; add a chart library only when historical charts are implemented.
- Persistence: SQLite through Python's `sqlite3` initially; no separate database server required.
- Deployment: compiled React assets and REST API served from one local FastAPI/Uvicorn instance on port 8000; Windows Task Scheduler launches a startup script once at boot. Future Linux migration may use systemd, but is not required now.

```mermaid
flowchart TD
    DEV[Network devices] --> COL[Python collectors]
    COL --> CACHE[Latest metrics in RAM]
    COL --> DB[(SQLite history)]
    CACHE --> API[REST API - FastAPI]
    DB --> API
    API --> UI[React dashboard]
    UI --> PHONE[Samsung browser - private LAN]
    TASK[Windows Task Scheduler] -->|Starts application at boot| COL
```

The application starts a background collection scheduler independently of HTTP requests. Collectors retrieve fresh readings, normalize them, and update the latest-metrics cache. Selected measurements are also written to SQLite when persistence is introduced. The API reads cached current data and database history; React calls the API, not the individual devices. Cache and database are parallel destinations, not sequential processing stages. The phone renders the frontend. The cache can be a small in-process dictionary protected against concurrent mutation; do not introduce Redis for this project.

Keep one Uvicorn worker initially to avoid duplicate collectors and divergent in-memory caches. Start/stop background work with application lifecycle hooks; prevent overlapping collections, bound concurrency, and clean up tasks/connections on shutdown. Blocking ping/SSH operations must not block the API event loop. Use timeouts and handle individual collector failures without taking down the dashboard.

## Suggested repository structure

Create directories only when their phase requires them; respect the actual repository layout if already established.

```text
homelab-nms/
  AGENTS.md
  README.md
  .gitignore
  .env.example
  docs/
  config/
    devices.example.yaml
    devices.yaml              # local config, not tracked
  backend/
    main.py                  # FastAPI entry point
    config.py
    models.py
    scheduler.py
    cache.py
    collectors/
      icmp.py
      arp.py
      system.py
      ssh.py
    routes/
    database.py              # when persistence is introduced
    requirements.txt
    tests/
  frontend/
    package.json
    src/
      components/
      pages/
      hooks/
      services/
      App.jsx
  scripts/
    start-dashboard.bat
  data/                      # local SQLite database and logs; not tracked
```

Use an example device config with IDs, labels, IPs, device types, and enabled collectors. Prefer a separate local configuration file rather than scattering IP literals throughout code. Use paths relative to a known project root with `pathlib`, not absolute paths to the owner's Windows user folder. Configuration should be validated at startup. Use stable device IDs rather than IP addresses as database identities. Do not hardcode credentials or machine-specific executable paths.

## Monitoring behavior

### Collection intervals (initial defaults; configurable)

| Metric | Interval |
|---|---|
| ICMP reachability and latency | 10 seconds |
| CPU, RAM, network-interface counters | 30 seconds |
| Temperature | 60 seconds |
| Disk capacity | 5 minutes |
| ARP discovery | 5 minutes |
| Hardware specifications | Startup, or manual refresh |
| Drive health (future) | 1 hour |
| Browser refresh | 5–10 seconds |

Do not run a fresh SSH command or scan on every browser fetch. Collect on schedule even when nobody is viewing the dashboard. Reuse a recent measurement until its next collection; show its collection timestamp and stale/unknown state as appropriate. Batch related SSH metrics when practical, use bounded timeouts, and back off on failures. Do not increase polling frequency just to create the appearance of live data.

### Data semantics

- Use UTC timestamps in ISO 8601 format in API responses and persistent records; render local time in the browser.
- Distinguish `reachable`, `unreachable`, `unknown`, and stale readings. A failed ping means no observed ICMP response, not proof that a device has powered off. Verify service health separately from host reachability.
- Keep last successful reading and last attempt/error separate. Never replace a failed reading with a fabricated zero. Missing/unsupported values should be `null` with a clear reason or status.
- Distinguish planned shutdowns or monitoring gaps from confirmed observations. The Windows host is not always on; data collection stops while it is off or asleep. Do not fill missing time ranges with invented readings or infer outages during those gaps.
- Parse platform-specific ping output carefully; Windows ping can report a reply from the local host saying destination unreachable and misleadingly show 0% loss. Test actual destination echo replies and error cases.
- ARP discovery is limited to the authorized local Layer 2 network; it does not guarantee a complete inventory. Discovered devices are not automatically authorized SSH targets.
- Network counters are cumulative; compute rates from differences between timestamped samples, handling resets/wrap and invalid intervals. Do not imply endpoint counters represent all switch/LAN traffic. Specify units explicitly (bytes, bits/s, milliseconds, Celsius, percent).
- On Debian, use read-only commands or `/proc`/`/sys` sources for CPU, memory, storage and network statistics. CPU percentage requires a valid sampling interval; load average is not CPU utilization. Temperature and SMART health are optional where hardware/tools support them.

## API and storage conventions

Use read-only JSON endpoints under `/api`. Start with:

- `GET /api/health` — application health, not proof all monitored devices are healthy.
- `GET /api/devices` — known device inventory and latest reachability.
- `GET /api/devices/{device_id}` — one device's details.
- `GET /api/devices/{device_id}/metrics` — latest available system/network readings.

Add history, events, storage and network overview endpoints only when their implementations exist. Return appropriate status codes (including 404 for unknown device IDs), consistent typed response models, and timestamps. React should use relative `/api/...` URLs in production. Configure only the specific dev origin or a Vite proxy if separate development servers are used.

When adding SQLite, keep `devices`, `system_metrics`, `network_metrics`, and `events` as initial candidate tables; adapt as needed. Use primary/foreign keys, parameterized SQL, and an index on device ID and timestamp for history queries. Enable foreign-key enforcement per connection. Keep transactions short and handle concurrent reads/writes safely. Use explicit schema initialization and migrations when schemas evolve. Store the database on local disk, outside static web assets and Git. Use a consistent SQLite backup mechanism if backing up while the app is running. Limit history queries and introduce configurable retention (suggested default: 30 days of raw metrics; longer-term aggregation later). Do not write duplicate readings simply because the browser polls again.

## Frontend design

Use a clean network-operations style consistent with the README diagrams: solid dark background, flat borders, no glow, no AI-style decorative graphics, restrained blue accents, readable white text, green/red/amber status indicators plus text labels. Suggested palette: background `#0D1117`, panels `#161B22`, border `#30363D`, text `#E6EDF3`, muted `#8B949E`, accent `#58A6FF`, healthy `#3FB950`, warning `#D29922`, error `#F85149`.

Prioritize the overview and device list. Later pages can include topology (documented links and port numbers), network/latency, storage, and events/history. Support a Samsung phone in landscape and portrait without horizontal scrolling; use responsive grids and large readable labels. Display actual measured values, timestamps, loading states, offline/stale states, and clear API errors. Keep a visible distinction between the monitoring host being unavailable and a monitored device being unreachable. Cancel polling on unmount, avoid overlapping requests, and do not reload the entire page for a metric update.

## Minimal security and operational boundaries

This is a private-LAN, read-only MVP, not an internet-facing administration platform. Keep security proportional: no OAuth/JWT, enterprise RBAC, cloud hosting, Docker, or dedicated firewall requirements for V1. Do not expose control endpoints for rebooting devices or changing network settings. Do not add internet-facing port forwarding, tunnels, or UPnP mappings. Start development bound to loopback; for approved LAN deployment restrict Windows Firewall to the private profile and trusted subnet/sources. Do not disable the firewall. Actual production bind address and port should be configurable.

Use a non-admin application account where feasible. For SSH, prefer a dedicated unprivileged account or the owner's existing non-root account, key authentication, and verified host keys; do not automatically accept unknown host keys or store passwords in source. If SSH cannot be authenticated, report the issue and leave metrics unavailable. Limit discovery to explicitly configured authorized LAN ranges. Never scan public networks or use arbitrary API input as a shell command or SSH destination.

Ignore `.env`, private keys, local device config, database files (including WAL/SHM), logs, exported switch configurations, `.venv`, `__pycache__`, test caches, and `node_modules` in Git. Commit only sanitized examples and lockfiles where applicable. Do not leak secrets in API responses or logs. Keep the existing public/private README decision with the owner; no real MAC addresses, credentials, public IPs, or configuration exports in public documentation.

## Incremental implementation roadmap

### Phase 1 — Backend foundation and ICMP (start here)

Inspect repository; initialize a minimal Python backend, dependency manifest, example config, `.gitignore`, and tests. Load the four documented infrastructure devices from configuration. Implement a Windows-compatible ICMP collector with timeouts, actual reply parsing, and structured results. Provide a simple command-line smoke test of configured devices. Unit-test success, timeout, destination-unreachable and invalid config cases with mocked subprocess results. Do not require a live LAN for tests. Acceptance: user can run the collector locally and see actual reachability/latency results or explicit errors. Stop after this phase unless more is requested.

### Phase 2 — Additional collectors and scheduler

Add local Windows psutil metrics, Debian SSH metrics, and authorized ARP discovery incrementally. Normalize results; introduce scheduled collection and latest-metrics cache with staleness/error handling. Acceptance: repeat collections occur independently of browser/API requests, with no invented values or overlapping runs.

### Phase 3 — REST API

Expose health, inventory, device detail and latest metrics. Test response schemas, missing readings, unknown IDs, and collector failures. Acceptance: local API returns real cached measurements without initiating new SSH/ping work per request.

### Phase 4 — React dashboard

Create responsive overview and device pages, API integration, status indicators, and error states. Add topology and further views only as needed. Acceptance: dashboard displays real available readings on a browser; phone layout can be tested with local LAN deployment after approval.

### Phase 5 — Historical monitoring

Add SQLite persistence, timestamped measurements, retention, history endpoints, charts and events. Acceptance: data survives restarts, chart queries are bounded, monitoring gaps remain visible, and duplicate frontend requests do not create duplicate samples.

### Phase 6 — Windows deployment

Build React and serve it with FastAPI on one host/port. Ensure API routes are not shadowed by frontend static-file or SPA fallback handling. Prepare a startup script, instructions for a private-network firewall rule, and Task Scheduler configuration (at startup, correct working directory and account, restart on failure, no forced short runtime limit). Let the owner approve and apply system changes. Acceptance: local access works outside VS Code and the phone can load the dashboard while Windows is on and awake. Document that PC sleep/shutdown interrupts monitoring.

### Phase 7 — Future expansion (out of scope for MVP)

Dedicated low-power Linux host and systemd, reliable switch-port telemetry or SNMP-capable hardware, storage expansion, SMART/RAID/backup monitoring, VLAN segmentation and additional services. Do not implement or purchase these prematurely. RAID redundancy is not a substitute for versioned backups.

## Coding and testing standards

Use clear module boundaries, meaningful names, Python type hints, small functions, and comments that explain non-obvious decisions. Use Pydantic models where appropriate for API contracts. Use structured logging or Python logging with sensible levels; no secrets. Favor subprocess argument lists with `shell=False`, timeouts and validated configuration. Keep collectors independently testable. Use pytest for backend unit/API tests; mock network/SSH operations. For frontend, follow existing package scripts, lint and build checks; add focused component tests when useful. Add dependencies deliberately and document install steps; avoid assuming a virtual environment or packages exist. Verify relevant tests and build commands before reporting completion, and never require access to private hardware in CI.

For each completed task, report: changed files, design decisions, tests actually run and results, commands for the owner to verify locally, remaining limitations, and the next suggested small step. Do not mark the whole application complete until it works end to end on the owner's network.
