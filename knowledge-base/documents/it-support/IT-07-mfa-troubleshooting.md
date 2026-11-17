---
document_id: IT-07
title: MFA Troubleshooting and Recovery
domain: IT Support
category: IT
version: "1.0"
effective_date: "2026-04-01"
owner: NovaTech IT (fictional)
review_status: approved
source: "Synthetic; based on Company Fact Sheet v0.3"
external_facts: []
---

# MFA Troubleshooting and Recovery

**Purpose and scope.** This guide helps when multi-factor authentication (MFA) doesn't work as expected: requests that don't arrive, using a code without a data connection, and recovering access. First-time setup and moving to a new phone are in *Passwords, Account Access and MFA*.

## When the approval request doesn't arrive

1. Open **Microsoft Authenticator** yourself. Pending requests often appear inside the app even if the notification didn't.
2. Check that notifications are allowed for Authenticator and that your phone is online.
3. Update the app and restart your phone.
4. Set your phone's date and time to **automatic**. A wrong clock can make MFA fail.

Then try signing in again. Sign-in requests expire after **60 seconds**, so an old notification can't be used.

## Signing in without a data connection

Microsoft Authenticator also shows a **6-digit code** for your NovaTech account, which works without mobile data or Wi-Fi on your phone. At the sign-in screen, choose to **use a verification code** and enter the current code. Each code changes every 30 seconds.

## Using SMS as a fallback

SMS codes are a fallback for when Microsoft Authenticator is temporarily unavailable, and only work if you added your mobile number to your Microsoft 365 security information beforehand. Go back to the app as your main method as soon as you can.

## Temporary access codes

If you can't use any MFA method, the IT helpdesk can issue a **temporary access code** after an identity check by video call.

- It's valid for **8 hours** and can be used **once**.
- Use it to sign in and register MFA on your device straight away.
- Never share it with anyone. The IT helpdesk won't ask you to read it back.

The helpdesk is available at it-help@novatech.example and on extension 2020, Monday to Friday, 08:00 to 20:00 IST. Identity checks happen during those hours. If your phone was lost or stolen, report that as a security incident immediately on extension 2911, which is available 24x7, without waiting for the helpdesk to open.

## Registering a second device

You can register Microsoft Authenticator on **up to 2 devices**, for example a phone and a tablet. A second device gives you a backup if one is lost or broken. Add it in your Microsoft 365 security information.

## FAQ

### Can a colleague approve an MFA request for me?

No. MFA requests must only be approved by you, on your own device, for a sign-in you started yourself. If a request appears that you didn't start, follow *Reporting an IT Security Incident*.

### I deleted Microsoft Authenticator by accident. What now?

Reinstall it. If your account doesn't come back in the app, use your other registered device or SMS fallback to add it again in your security information. If you have no other method, contact the IT helpdesk for an identity check and a temporary access code.
