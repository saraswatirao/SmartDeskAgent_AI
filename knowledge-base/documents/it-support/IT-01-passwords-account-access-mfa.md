---
document_id: IT-01
title: Passwords, Account Access and MFA
domain: IT Support
category: IT
version: "1.1"
effective_date: "2026-04-01"
owner: NovaTech IT (fictional)
review_status: approved
source: "Synthetic; based on Company Fact Sheet v0.3"
external_facts: []
---

# Passwords, Account Access and MFA

**Purpose and scope.** This guide explains NovaTech's password rules, how to reset your password or unlock your account yourself, and how to set up and maintain multi-factor authentication (MFA). It applies to every NovaTech employee and covers your NovaTech account, which you use for Microsoft 365, the VPN, PeopleHub and the NovaDesk IT Portal.

## Password rules

Your NovaTech password must:

- be at least **14 characters** long. A passphrase (several unrelated words) is recommended because it's long and easy to remember;
- not be any of your **last 10 passwords**.

NovaTech passwords **don't expire on a schedule**, so you won't be forced to change yours every few months. If you think anyone else knows it or that your account has been compromised, **tell the security team first** on extension 2911 or at security@novatech.example, then **change your password immediately** (see *Reporting an IT Security Incident*).

Never share your password with anyone, including IT staff. The IT helpdesk will never ask for it.

## Resetting your password yourself

If you've forgotten your password, reset it yourself through the **Self-Service Password Portal** at https://passwords.novatech.example:

1. Open https://passwords.novatech.example on any device.
2. Select **Forgot password** and enter your NovaTech email address.
3. Approve the verification request in your MFA app (Microsoft Authenticator).
4. Choose a new password that meets the password rules above.
5. Sign in again on your laptop and phone with the new password.

If you can't complete the reset, for example because you no longer have access to your MFA app, contact the IT helpdesk (see *Getting help*).

## Account lockout

Your account locks after **5 failed sign-in attempts** in a row. It unlocks automatically after **30 minutes**. To unlock it immediately, reset your password in the Self-Service Password Portal.

If your account locks repeatedly without you mistyping your password, an old password may be saved on another device (for example an old phone still trying to sync email). Update the password on your other devices. If you don't recognise the sign-in attempts, report it as a security incident.

## Setting up MFA

MFA is required for **Microsoft 365, the VPN, PeopleHub and the NovaDesk IT Portal**. New joiners must set it up **at their first successful sign-in**, normally on their first working day. If their equipment or access is delayed, they set it up when access becomes available.

NovaTech's approved MFA app is **Microsoft Authenticator**. SMS codes are available only as a fallback.

1. Install **Microsoft Authenticator** from your phone's app store.
2. On your laptop, sign in to Microsoft 365 with your NovaTech account. When asked for more information to keep your account secure, select **Next**.
3. In Microsoft Authenticator, add a **work or school account** and scan the QR code shown on your laptop.
4. Approve the test notification on your phone to finish setup.

## Changing or losing your phone

**Getting a new phone:** set up Microsoft Authenticator on the new phone and add your NovaTech account in your Microsoft 365 security information **before** you reset or hand in the old phone.

**Lost phone, or no access to your MFA app:** contact the IT helpdesk. After an **identity check by video call**, IT issues a **temporary access code** so you can sign in and register MFA on your new device. If the phone was lost or stolen, also report it as a security incident.

## Getting help

**NovaDesk IT helpdesk:** it-help@novatech.example, extension **2020**, Monday to Friday, 08:00 to 20:00 IST. You can also raise a request in the NovaDesk IT Portal at https://it.novatech.example.

## FAQ

### How often do I have to change my password?

Only when you need to. NovaTech passwords don't expire on a schedule. If you think it has been exposed, tell the security team first, then change your password immediately.

### Can I reuse an old password?

Not one of your last 10 passwords. Choose a new passphrase of at least 14 characters.

### I'm locked out and can't wait 30 minutes. What can I do?

Reset your password in the Self-Service Password Portal at https://passwords.novatech.example. Resetting also unlocks your account straight away.

### Can I use SMS codes instead of the authenticator app?

SMS codes are only a fallback. Microsoft Authenticator is NovaTech's approved MFA method, and you should use it as your main method.
