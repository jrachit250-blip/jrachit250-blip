# Lab 01 — Two-router static routing

> **Status:** Documentation baseline — run the topology and add your own Packet Tracer screenshots and verification output before marking this lab complete.

## Objective

Connect two separate IPv4 LANs through two routers using a point-to-point transit network and static routes. The goal is to understand how a router forwards traffic when the destination network is not directly connected.

## Topology

```text
PC-A                 R1                 R2                 PC-B
10.10.10.10/24       LAN: .1            LAN: .1            192.168.10.10/24
GW 10.10.10.1   2.2.2.1/29 --- 2.2.2.2/29   GW 192.168.10.1
   LAN-A                                                     LAN-B
10.10.10.0/24                                         192.168.10.0/24
```

Use the appropriate router interface names for your Packet Tracer devices. The interface identifiers below are placeholders; check the device model and cabling before entering configuration.

## Addressing plan

| Device/interface | IPv4 address | Purpose |
|---|---:|---|
| PC-A | `10.10.10.10/24` | Host on LAN-A |
| R1 LAN interface | `10.10.10.1/24` | Default gateway for LAN-A |
| R1 transit interface | `2.2.2.1/29` | Router-to-router link |
| R2 transit interface | `2.2.2.2/29` | Router-to-router link |
| R2 LAN interface | `192.168.10.1/24` | Default gateway for LAN-B |
| PC-B | `192.168.10.10/24` | Host on LAN-B |

Transit network: `2.2.2.0/29`  
LAN-A: `10.10.10.0/24`  
LAN-B: `192.168.10.0/24`

## Configuration

### Router R1

Replace `<LAN_INTERFACE>` and `<TRANSIT_INTERFACE>` with the actual interface IDs on your router.

```text
enable
configure terminal
hostname R1

interface <LAN_INTERFACE>
 ip address 10.10.10.1 255.255.255.0
 no shutdown
exit

interface <TRANSIT_INTERFACE>
 ip address 2.2.2.1 255.255.255.248
 no shutdown
exit

ip route 192.168.10.0 255.255.255.0 2.2.2.2
end
write memory
```

### Router R2

```text
enable
configure terminal
hostname R2

interface <TRANSIT_INTERFACE>
 ip address 2.2.2.2 255.255.255.248
 no shutdown
exit

interface <LAN_INTERFACE>
 ip address 192.168.10.1 255.255.255.0
 no shutdown
exit

ip route 10.10.10.0 255.255.255.0 2.2.2.1
end
write memory
```

### End-host addressing

- PC-A: IP `10.10.10.10`, mask `255.255.255.0`, gateway `10.10.10.1`
- PC-B: IP `192.168.10.10`, mask `255.255.255.0`, gateway `192.168.10.1`

## Verification checklist

Run these commands on the routers:

```text
show ip interface brief
show ip route
show running-config
ping 2.2.2.2
```

Then test from PC-A:

```text
ping 10.10.10.1
ping 2.2.2.2
ping 192.168.10.1
ping 192.168.10.10
tracert 192.168.10.10
```

Repeat in the reverse direction from PC-B.

**Do not mark the lab successful until the end-to-end host ping works in both directions.** Add screenshots of the topology, interface status, routing tables, and successful ping results here after running the simulation.

## Troubleshooting

| Symptom | What to inspect |
|---|---|
| Interface is down | Correct port, cable, `no shutdown`, interface status |
| Router-to-router ping fails | Transit IPs, /29 mask, cabling, interface state |
| Local gateway works but remote LAN fails | Static route on both routers, next-hop reachability |
| One direction works only | Return route and host default gateway |
| Host cannot reach its gateway | Host IP/mask, switch connection, router LAN interface |

## What this lab demonstrates

- Directly connected networks appear in the routing table when interfaces are correctly addressed and active.
- A static route tells a router which next hop to use for a remote destination network.
- Successful communication requires a forward path **and** a return path.
- A host's default gateway is the router interface on its local subnet.

## Evidence to add

- [ ] Packet Tracer topology screenshot
- [ ] `show ip interface brief` from R1 and R2
- [ ] `show ip route` from R1 and R2
- [ ] Successful PC-A to PC-B ping
- [ ] Successful PC-B to PC-A ping
- [ ] One troubleshooting note from your own run

---

*This is a reproducible lab guide, not a claim that the topology has already been executed or verified.*
