---
document_id: IT-02
title: VPN and Remote Access
domain: IT Support
category: IT
version: "1.0"
effective_date: "2026-04-01"
owner: NovaTech IT (fictional)
review_status: approved
source: "Synthetic; based on Company Fact Sheet v0.2"
external_facts: []
---

# VPN and Remote Access

**Purpose and scope.** This guide explains when you need NovaTech's VPN, how to install and connect with the **NovaConnect VPN** client, and how to fix common connection problems. It covers **Windows 11, macOS 14 or later, and Ubuntu 22.04 or later**, which are the platforms NovaConnect supports.

## When you need the VPN

Use the VPN whenever you access **NovaTech internal systems from outside the office network**, for example when working from home or travelling. In the office, on the NovaTech-Corp Wi-Fi, you don't need it.

The VPN uses your NovaTech account and **MFA**. Make sure MFA is set up before you connect for the first time (see *Passwords, Account Access and MFA*).

## Installing NovaConnect

Install NovaConnect from the **NovaDesk IT Portal** at https://it.novatech.example: go to **Software > NovaConnect VPN** and choose your platform.

**Windows 11**

1. Download the Windows installer from the portal and run it.
2. Follow the prompts to finish installing. NovaConnect appears in the system tray.

**macOS 14 or later**

1. Download the macOS package from the portal and open it.
2. Follow the installer. When macOS asks you to allow the VPN configuration, select **Allow**.

**Ubuntu 22.04 or later**

1. Download the Ubuntu package from the portal.
2. Install it with your software installer or package manager, following the instructions shown on the portal page.

## Connecting

1. Open NovaConnect.
2. If asked for a server, enter **vpn.novatech.example**.
3. Sign in with your NovaTech email address and password.
4. Approve the MFA request in Microsoft Authenticator.
5. Wait until NovaConnect shows **Connected** before opening internal systems.

Disconnect when you no longer need internal systems.

## Common problems and fixes

**"Authentication failed"**
- Check that you're using your current NovaTech password. If you recently changed it, use the new one.
- Make sure you approved the MFA request.
- If your account is locked, reset your password in the Self-Service Password Portal (see *Passwords, Account Access and MFA*).

**NovaConnect can't reach the server**
- Check that your internet connection works (open any public website).
- Check that the server is set to **vpn.novatech.example**.
- Quit and reopen NovaConnect, then try again.

**Connected, but internal sites don't load**
- Disconnect and reconnect.
- Restart your laptop and connect again.

If none of these fixes work, contact the IT helpdesk at it-help@novatech.example (extension 2020, Monday to Friday, 08:00 to 20:00 IST) or raise a request in the NovaDesk IT Portal.

## FAQ

### Do I need the VPN when I'm in the office?

No. On the NovaTech-Corp Wi-Fi you're already on the office network. You only need the VPN to reach internal systems from outside the office network.

### Why does the VPN ask for MFA every time?

MFA is required for VPN access to protect NovaTech's internal systems. Approve the request in Microsoft Authenticator each time you connect.
