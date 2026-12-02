
# Homelab NMS

This is a personal homelab focused on networking, Linux server administration, network storage, infrastructure monitoring, and software development. The long-term goal is to build a self-hosted Network Management System (NMS) that provides storage, personal hosting, ad blocking, and hands on experience on network desgin.

## Project Status

**Application Phase 1: Backend foundation and ICMP implemented.** The managed switch, Windows workstation, and Debian server were already configured and tested. The repository now includes a validated device inventory and a one-shot Windows ICMP collector. Scheduling, the REST API, persistence, and the dashboard remain future phases.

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
├── frontend/             # React dashboard (planned)
├── scripts/              # Deployment and automation (planned)
└── .gitignore
```

## Phase 1 Backend Foundation

Phase 1 deliberately performs one collection run from the command line. It does not start a web server or a background scheduler yet. Each result is a JSON object with a UTC attempt time, target, status, and measured latency when an actual echo reply was observed from that target.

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
| `backend/requirements.txt` | Phase 1 runtime and test dependencies. FastAPI is deferred until the REST API phase. |

Stable device IDs are separate from addresses so later history can continue to identify the same equipment if an address changes. The collector uses an argument list with `shell=False`, the Windows per-reply timeout, and a separate process deadline. A successful `ping.exe` exit code alone is never considered proof of target reachability because Windows can report a local destination-unreachable response as a received packet.

Current limitations: collection is manual and Windows-only, values are not cached or stored, and ICMP says nothing about service health. Those are deliberate Phase 1 boundaries.

