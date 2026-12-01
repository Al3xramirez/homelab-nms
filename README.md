
# Homelab NMS

This is a personal homelab focused on networking, Linux server administration, network storage, infrastructure monitoring, and software development. The long-term goal is to build a self-hosted Network Management System (NMS) that provides storage, personal hosting, ad blocking, and hands on experience on network desgin.

## Project Status

**Phase 1: Physical network operational.** The managed switch, Windows workstation, and Debian server have been configured and tested. Development of the monitoring application has not started.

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

## Planned Repository Structure

```text
homelab-nms/
├── README.md
├── docs/                 # Network diagrams, inventory and troubleshooting
├── backend/              # Python collectors and FastAPI (planned)
├── frontend/             # React dashboard (planned)
├── scripts/              # Deployment and automation (planned)
└── .gitignore
```

