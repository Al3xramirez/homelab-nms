
# Homelab NMS

This is a personal homelab focused on networking, Linux server administration, network storage, infrastructure monitoring, and software development. The long-term goal is to build a self-hosted Network Management System (NMS) that provides storage, personal hosting, ad blocking, and hands on experience on network desgin.

## Project Status

**The localhost dashboard is implemented.** FastAPI serves cached ICMP, Windows and Debian system readings, and optional passive ARP discovery. The React dashboard shows those readings at `http://127.0.0.1:8000`. Historical monitoring and private LAN deployment are future increments.

## Network Topology
<img width="1000" height="500" alt="Homelab Network Topology Infographic" src="https://github.com/user-attachments/assets/51d59998-5f71-4b0e-b7c0-3c35c58948d8" />


## Hardware Inventory

| Device | Hardware / OS | Role |
|---|---|---|
| RTR-01 | NETGEAR R6260 | Default gateway, DHCP, internet access, Wi-Fi |
| SW-01 | TP-Link TL-SG108E v6 | Eight-port Gigabit Easy Smart Layer 2 switch |
| Workstation | Windows PC, Intel I211 Gigabit Ethernet | Development, administration, future NMS host |
| Server | Older HP laptop, Debian Linux, approximately 4 GB RAM | SSH, SFTP, future network storage |
| Display | Samsung Android phone | Planned wireless dashboard display |
| Storage | Spare SATA SSD | Planned storage expansion |

## IP Address Inventory

**Network:** `192.168.1.0/24`  
**Subnet mask:** `255.255.255.0`  
**Default gateway:** `192.168.1.1`

| Device | Interface / port | IPv4 address | Assignment |
|---|---|---|---|
| RTR-01 | LAN | `192.168.1.1` | Router LAN address |
| SW-01 | Management / uplink on port 1 | `192.168.1.240` | Manual static |
| Windows workstation | Ethernet / port 2 | `192.168.1.241` | Manual static |
| Debian server | `eno1` / port 3 | `192.168.1.242` | Manual static |
| Samsung phone | Wi-Fi | Dynamic | DHCP |

The Windows and Debian Ethernet interfaces use Cloudflare DNS (`1.1.1.1` and `1.0.0.1`). Wi-Fi interfaces retain independent DHCP settings.

> **Addressing limitation:** The manually assigned addresses are provisional. No active conflicts were observed during setup, but the router's DHCP pool has not been verified. In other words, I forgot the credentials to my router and don't want to reset it just yet lmao.

## Switch Port Map

<img width="1774" height="887" alt="Switch Port Map_ Network Overview" src="https://github.com/user-attachments/assets/2aed7596-7152-4c90-ad15-e9cf2603ffee" />

The network currently uses a single LAN and the default VLAN configuration. VLAN segmentation is planned for a later phase.

## Implemented Features

- Installed and configured the managed switch using the TP-Link Easy Smart Configuration Utility.
- Assigned static IPv4 addresses to the switch, workstation, and Debian Ethernet interface.
- Verified router DHCP traffic through the switch before configuring manual addresses.
- Verified Gigabit full-duplex links on the router uplink and workstation connection.
- Inspected switch transmit/receive counters and observed zero bad packets on the initial active ports.
- Verified local and internet connectivity using ICMP and DNS tests.
- Configured Debian networking persistently using NetworkManager (`nmcli`).
- Configured a Windows inbound ICMPv4 rule restricted to the private network profile and local subnet.
- Verified bidirectional ping and SSH access to Debian over Ethernet.
- Exported a baseline switch configuration backup for future recovery.

SFTP previously worked over Wi-Fi; verification using the new wired address remains a follow-up task.



## Future Network Management System

The planned application will collect device information, normalize measurements into JSON, retain historical records, and display a responsive dashboard on a Samsung phone connected to the local network.

### Planned Technology Stack

The dashboard will essentially be a NMS, hosted locally on my windows PC for now (until I'm able to just run the program on a potato like a raspi so it can continuously give info on the home-lab without turning off). It will retrieve info from the router, switch, windows pc, and Debian Laptop for now using ICMP, ARP, psutil and SSH. Python collectors will have a scheduled background polling every X times throughout the day, will read from the historical information on SQLite, and make information accessible through REST endpoints via FastAPI, eventually converting all JSON data into a lovely frontend. In the end I will have this dashboard setup via a android phone that will simply go to the local hosted program. Why

#
<img width="1536" height="1024" alt="Network Monitoring System Flowchart" src="https://github.com/user-attachments/assets/d18be596-b301-46ae-acfb-bb05702d7dae" />

The TL-SG108E does not provide standard SNMP monitoring, soooo will have to find a way to implement this to the dashboard using a variety of tools i could probably find.

## Current and Planned Repository Structure

```text
homelab-nms/
├── README.md
├── docs/                 # Network diagrams, inventory and troubleshooting
├── config/               # Sanitized example and ignored local device inventory
├── backend/              # Python configuration, models, collectors, CLI and tests
├── frontend/             # React dashboard and Vite build
├── scripts/              # Deployment and automation (planned)
└── .gitignore
```

## Phase 1 Backend Foundation

The one-shot smoke test prints a JSON object for each configured target with its UTC attempt time, status, and measured latency when the target sends an echo reply.

### Prerequisites and setup (Windows PowerShell)

- Python 3.10 or newer
- Windows `ping.exe` (included with Windows)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
Copy-Item config\devices.example.yaml config\devices.yaml
```

Review `config\devices.yaml` before running. It is ignored by Git because runtime addresses may change and later phases may add private settings.

Run one ping attempt for every device with the `icmp` collector enabled:

```powershell
python -m backend.smoke_test
```

To use the sanitized example without creating a local copy, or to temporarily change the timeout:

```powershell
python -m backend.smoke_test --config config\devices.example.yaml --timeout-ms 1500
```

The statuses have intentionally narrow meanings:

- `reachable`: a reply line from the exact configured IPv4 address included latency and TTL data.
- `unreachable`: no valid target echo reply was observed before `ping.exe` completed. This does not prove the device is powered off; ICMP may be filtered.
- `unknown`: the collector itself could not make a reliable observation, for example because `ping.exe` was unavailable or failed to exit.

Run the mocked unit tests (they do not contact the LAN):

```powershell
python -m pytest backend\tests
```

### Phase 1 files and decisions

| Path | Purpose |
|---|---|
| `config/devices.example.yaml` | Sanitized inventory for the four infrastructure devices and the configurable ICMP timeout. |
| `backend/models.py` | Small immutable models for devices, configuration, status, and normalized ICMP results. |
| `backend/config.py` | YAML loading and startup validation for required fields, IPv4 addresses, timeouts, collectors, and duplicate identities. |
| `backend/collectors/icmp.py` | Bounded `ping.exe` invocation and conservative reply parsing. It checks the reply source instead of trusting exit code or packet-loss summaries. |
| `backend/smoke_test.py` | One-shot command-line runner that prints machine-readable JSON and continues across unreachable devices. |
| `backend/tests/` | Mocked success, timeout, misleading destination-unreachable, process failure, and invalid-configuration coverage. |
| `backend/requirements.txt` | Runtime and test dependencies for the collectors and CLI. |

Stable device IDs are separate from addresses so later history can continue to identify the same equipment if an address changes. The collector uses an argument list with `shell=False`, the Windows per-reply timeout, and a separate process deadline. A successful `ping.exe` exit code alone is never considered proof of target reachability because Windows can report a local destination-unreachable response as a received packet.

## Phase 2 Scheduled ICMP

With the Phase 1 environment and local inventory already set up, run two rounds from the repository folder in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m backend.monitor --rounds 2
```

Leave off `--rounds 2` to keep polling while the terminal is open. Press Ctrl+C to stop. The first round starts right away, with the next round targeting 10 seconds after the first started. A round that runs longer than the interval finishes and waits a full interval before retrying. You can set `interval_seconds` under `collection.icmp` in `config/devices.yaml` to an integer from 1 to 3600. Existing configs use 10 seconds by default.

Each output line includes a round number and the current status for one device. `last_attempt` contains the newest observation or error. `last_successful` holds the most recent echo reply and stays empty until the device replies. `stale` marks a latest attempt that is at least two intervals old. ICMP measures reachability from the monitoring host. Monitoring pauses while Windows is asleep, and the cache starts empty each time the process runs.

| Path | Purpose |
|---|---|
| `backend/scheduler.py` | Schedules each collector at its own interval. Blocking work runs on worker threads, and each collector completes its current round before starting another. |
| `backend/cache.py` | Keeps the latest attempt and successful reading per device and collector in memory. A lock protects cache reads and writes. |
| `backend/monitor.py` | Starts the scheduler from the terminal and prints JSON snapshots from the cache. |

## Phase 2 Windows CPU and Memory

Install the updated dependencies in the existing virtual environment, then try one collection round with the example inventory from the Windows NMS host.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m backend.monitor --config config\devices.example.yaml --rounds 1
```

To use your own inventory, add `local_system` under `enabled_collectors` for `PC-01` in `config/devices.yaml`. Keep the existing `icmp` entry. The monitor reads CPU and memory from the machine running it and associates those readings with the one configured Windows host.

```yaml
    enabled_collectors:
      - icmp
      - local_system
```

The `local_system` output includes system-wide CPU utilization and RAM usage as percentages, plus total and available physical RAM in bytes. The collector measures CPU over 0.2 seconds and reads RAM in the same attempt. If either read fails, the attempt reports an error and the cache keeps the previous successful sample. Local system collection defaults to 30 seconds, configurable through `collection.local_system.interval_seconds`. Its latest attempt becomes stale after two intervals.

`--rounds` applies to each enabled collector. With the default intervals, a two-round run waits about 30 seconds for local system readings and about five minutes for ARP discovery when enabled. Continuous monitoring uses the same command with the flag omitted.

Run the unit tests with `.\.venv\Scripts\python.exe -m pytest backend\tests`.

## Phase 2 Debian CPU and Memory over SSH

Install the updated dependencies, then enable `ssh` for `NAS-01` in your local `config/devices.yaml`. Set `username` to the non-root account you use on Debian. Keep your existing device ID and IPv4 address.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

```yaml
    enabled_collectors:
      - icmp
      - ssh
    ssh:
      username: your-debian-user
      # key_file: ~/.ssh/id_ed25519
```

Set `key_file` if the monitor should use a specific unencrypted private key. Omit it to use an SSH agent, including when your agent holds a passphrase-protected key. Keep private keys outside the repository. SSH defaults to port 22 and verifies the server against `~/.ssh/known_hosts`. You can override those defaults with `port` and `known_hosts_file` in the device's `ssh` block. Relative file paths resolve from the inventory folder.

To check whether your usual PowerShell login already works with a key, substitute your Debian username and run this command. If the host key is new, verify its fingerprint against the Debian console before accepting it through your normal OpenSSH login.

```powershell
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes your-debian-user@192.168.1.242 true
```

Run one monitor round and look for the line with `"collector": "ssh"`. A successful line reports CPU usage, RAM usage, and RAM bytes in `last_attempt.metrics`.

```powershell
.\.venv\Scripts\python.exe -m backend.monitor --rounds 1
```

The SSH collector runs a fixed read-only command with no elevated privileges. It compares two aggregate CPU counter samples one second apart and reads total and available physical RAM from `/proc/meminfo`. One SSH connection serves each attempt. The default polling interval is 30 seconds and the default timeout for TCP connect and the SSH session is 5 seconds each. Both are configurable under `collection.ssh`. Repeated failures lengthen the retry interval up to eight times the base interval, and a successful collection restores the normal cadence. Failed attempts report `unknown` and preserve the last successful metrics in memory. ICMP reachability continues on its own schedule.

A connection timeout means the monitor could not open the SSH connection. Check the Debian address and that SSH is listening before troubleshooting keys. An authentication failure means the connection reached the authentication stage. For unattended collection, use a key already authorized for the Debian account.

## Phase 2 Passive LAN Discovery

To enable discovery, add this block under `collection` in your local `config/devices.yaml`, at the same indentation as `icmp`, `local_system`, and `ssh`. Use the subnet and Windows interface address for the LAN you want to monitor.

```yaml
  arp:
    network: 192.168.1.0/24
    interface_ipv4: 192.168.1.241
```

The collector uses `arp.exe -a -N` to read Windows' cache for that interface. The scope must be an explicit private IPv4 subnet containing the interface address. Results contain unicast IP-to-MAC mappings already cached by Windows. Entries may be old, and devices that haven't exchanged traffic with Windows may be absent. The observation timestamp records when the monitor read the table. Device reachability and SSH still use the configured inventory.

Run one round from the project folder in Windows PowerShell.

```powershell
.\.venv\Scripts\python.exe -m backend.monitor --rounds 1
```

Look for the line with `"collector": "arp"`. A successful read has `"status": "available"` and an array of `neighbors` in `last_attempt`. If Windows can't read the configured table, the latest attempt reports `unknown` and the cache preserves the previous successful read. Keep real MAC addresses out of public screenshots and logs.

The default interval is five minutes and the command timeout is five seconds. Override either using `interval_seconds` or `timeout_seconds` in the ARP block.

## Run the Localhost Dashboard

Use the existing Python virtual environment and local `config/devices.yaml`. On a fresh checkout, create them using the Phase 1 setup above. Building the dashboard requires [a Node.js version supported by Vite](https://vite.dev/guide/).

From the repository folder in PowerShell, install updated dependencies and build the frontend.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

Start the server and open **http://127.0.0.1:8000/** in your browser. Keep the terminal open while you test and press Ctrl+C to stop.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Use one worker because each server process owns its own collector schedules and memory cache. The API reads the cache and the browser refreshes roughly every five seconds. Devices show unknown until their first readings arrive. SSH system metrics depend on the Windows SSH agent if you configured agent authentication. ARP discovery appears when enabled in your local inventory.

| Path | What it does |
|---|---|
| `backend/main.py` | Starts collection with FastAPI and serves the built dashboard. |
| `backend/state.py` | Owns the schedulers and latest-readings caches for the running server. |
| `backend/api.py` | Returns typed JSON from the caches. |
| `frontend/src/App.jsx` | Displays device cards and polls the local API. |

The read-only endpoints are `/api/health`, `/api/devices`, `/api/devices/{device_id}`, `/api/devices/{device_id}/metrics`, and `/api/discovery/arp`. `/api/health` reports server health. Unknown device IDs return HTTP 404. The browser-facing discovery response includes cached IPs. The server reads its inventory from the ignored local config.

For frontend development, keep Uvicorn running on port 8000 and launch `npm.cmd --prefix frontend run dev` in a second terminal. Vite serves the page at `http://127.0.0.1:5173/` and proxies `/api` to the backend. Rebuild after frontend edits to use the single-port setup.

Run backend tests with `.\.venv\Scripts\python.exe -m pytest backend\tests`. This localhost version keeps current readings in memory while Windows and the server are running. Historical storage is the next increment.

