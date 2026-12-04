# Networking & Cloud Engineering

> A focused learning track documenting the fundamentals behind connected systems and cloud infrastructure.

![Networking and cloud architecture study](./assets/network-cloud-banner.svg)

## Direction

My primary technical direction is **computer networking and cloud infrastructure**. I am building the fundamentals step by step: understanding how packets move, how networks are segmented, and how cloud components communicate securely.

This page is a learning portfolio. Topics below describe the areas I am studying and intend to document through reproducible labs; they are not claims of production deployment experience.

## Learning map

| Domain | Topics |
|---|---|
| Network fundamentals | OSI and TCP/IP models, Ethernet, MAC and IP addressing, subnetting |
| Routing & switching | Static routing, VLANs, trunking, inter-VLAN routing, routing tables |
| Network troubleshooting | `ping`, `traceroute`, `ipconfig`, `ip`, `arp`, `nslookup`, `netstat` |
| Cloud networking | VPC concepts, public/private subnets, route tables, gateways, security groups |
| Systems | Linux fundamentals, shell, processes, services, basic Python automation |

## Lab portfolio

Each lab is documented with a topology, addressing table, configuration, verification commands, and troubleshooting guidance. Execution evidence is added only after the lab has actually been run.

### Planned lab sequence

1. **[Two-router static routing](./labs/01-two-router-static-routing.md)** — separate IPv4 networks connected through a point-to-point link. A reproducible configuration guide is published; execution evidence is still to be added.
2. **VLAN segmentation** — access ports, trunk links, and inter-VLAN communication.
3. **Subnetting practice** — plan address ranges and validate host/network boundaries.
4. **Linux network diagnostics** — inspect interfaces, routes, DNS, sockets, and connectivity.
5. **Cloud VPC design** — map public and private subnets, route tables, and security boundaries.

## How I document a lab

- Objective and expected outcome
- Topology and IP addressing plan
- Configuration or commands used
- Verification evidence
- Troubleshooting notes and key takeaways

## Current focus

**Networking fundamentals → CCNA-level routing and switching → Linux networking → cloud networking concepts.**

I prefer understanding the packet path and the reason behind each configuration over memorising commands.
