---
document_id: IT-06
title: VPN Troubleshooting
domain: IT Support
category: IT
version: "1.0"
effective_date: "2026-04-01"
owner: NovaTech IT (fictional)
review_status: approved
source: "Synthetic; based on Company Fact Sheet v0.3"
external_facts: []
---

# VPN Troubleshooting

**Purpose and scope.** This guide helps you fix NovaConnect VPN problems that go beyond a simple sign-in failure: dropped connections, slow performance, client errors and connecting from public networks. It applies to NovaTech-managed laptops on the platforms NovaConnect supports, listed in *VPN and Remote Access*. It does not cover other operating systems or personal devices.

## Why NovaConnect disconnects

NovaConnect ends a session in two situations, both by design:

- after **30 minutes without activity**;
- after **12 hours** connected, even if you're active.

When this happens, connect again and approve the MFA request. If you're disconnected more often than this, check your internet connection first, then restart NovaConnect. Frequent drops on one network but not on another usually point to that network rather than to NovaConnect.

## When the VPN feels slow

Only traffic to NovaTech internal systems goes through the VPN, so public websites and Microsoft 365 aren't affected by it. If internal systems are slow:

1. Test a public website. If that's slow too, the problem is your internet connection.
2. Move closer to your router, or use a wired connection.
3. Disconnect and reconnect NovaConnect.
4. Restart your laptop if you haven't done so recently.

## NovaConnect error messages

| Message | What it means | What to do |
|---|---|---|
| **Client out of date** | Your NovaConnect version is no longer accepted | Install the latest version from **NovaDesk IT Portal > Software > NovaConnect VPN** |
| **MFA timed out** | The request wasn't approved within 60 seconds | Connect again and approve the new request promptly |
| **Too many sessions** | You're already connected on 2 devices, the limit | Disconnect from the other device, then try again |
| **Device not compliant** | Your laptop is missing required security updates | Install pending updates, restart, then try again |

For **"Authentication failed"**, see *VPN and Remote Access*.

## Connecting from public or hotel networks

Many public networks ask you to accept terms in a browser first. Open any public website, complete the network's sign-in page, and then connect NovaConnect. If the network blocks VPN connections, use a phone hotspot or another trusted network. Don't open internal systems on a shared computer.

## What to send the IT helpdesk

If these steps don't help, raise a request in the NovaDesk IT Portal at https://it.novatech.example or contact the helpdesk at it-help@novatech.example, extension 2020 (Monday to Friday, 08:00 to 20:00 IST). Include:

- your operating system and NovaConnect version;
- the exact error message and the time it happened;
- the kind of network you were on (home, hotspot, public);
- the log file from **NovaConnect > Help > Export logs**.

If you can't do your job without the VPN, say so in your request, so that it can be prioritised.

## FAQ

### Can I run another VPN at the same time as NovaConnect?

No. Other VPN software can block NovaConnect, so turn it off first. Only NovaConnect is approved for reaching NovaTech internal systems.

### Can I install NovaConnect on my personal laptop?

No. NovaConnect is supported on NovaTech-managed laptops only.

### Why am I asked to approve MFA again in the middle of the day?

Your session ended, either after 30 minutes without activity or after 12 hours connected. Connect again and approve the request. If you get a prompt when you didn't try to connect, don't approve it: report it as a security incident on extension 2911.
