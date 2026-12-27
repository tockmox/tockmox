---
okf_version: "0.2"
type: HowTo
title: "Start using Tockmox"
description: "For people who were given an account: choose your password, sign in, open chat and ask your first question."
tags: [getting-started, users, chat, sign-in]
status: stable
generated:
  by: hand
  at: 2026-12-23
tockmox:
  classification: public
  audience: [operator]
---

# Start using Tockmox

Tockmox gives you a private AI chat, run by someone you know. This page takes you from your invitation to your first question. It takes about five minutes.

## Before you begin

Your administrator sends you:

- **a link** to choose your password. It works for a limited time;
- **an address** that starts with `https://auth.`;
- **your username.** You need it to sign in. If it is missing, ask for it.

They may also need a minute with your computer, to set up its certificate. **If your browser warns that the page is not safe, stop and tell them.** Do not click past the warning.

## 1. Choose your password

1. Open the link.
2. Enter a new password twice, and save it in your password manager. It needs **at least 8 characters**, and passwords that are easy to guess are refused.
3. Click **Continue**.

## 2. Sign in

1. Open the address that starts with `https://auth.`.
2. Enter your username and your new password.

You see a page of tiles. Bookmark it.

## 3. Ask your first question

1. Click the **Open WebUI** tile. This is the chat, and it opens in a new tab.
2. If a sign-in page opens, click **Continue with Tockmox SSO**. Do not fill in the email and password fields there.
3. Look at the message box. The model's name is at its bottom right. If there is only one, it is already selected.
4. Enter a question, and press Enter. The first answer can take a few minutes.

![A first reply, served by a local model through the gateway](../assets/getting-started/chat-first-reply.jpg)

**Success condition:** the answer appears and finishes. That is all you need to start.

## Good to know

- **Check important answers.** AI models can be wrong and still sound sure.
- **Who can see your chats?** Your chats are stored on your administrator's system. The chat does not show them to administrators unless yours turned that on. **That is not a guarantee:** someone who runs the system still has ways to read them. Ask yours what they chose.
- **Do questions leave the building?** That depends on the model. Some run on your administrator's own computers, and others are hosted by a company. Ask which is which.
- **On a shared computer,** sign out of the chat **and** of the page with the tiles. One does not sign you out of the other.
- **You may see other tiles,** such as Grafana. You do not need them for chat. The **ntfy** tile asks for a different password, which you do not have.

## If something goes wrong

| What you see | What to do |
|---|---|
| A warning that the page is not safe | Stop, and tell your administrator that this device needs the certificate |
| The password link does not work | It has probably expired. Ask for a new one |
| You do not know your username | Ask your administrator. It is not always your email address |
| There are no tiles | Ask your administrator to add you to the `tockmox-users` group |
| There is no model to select | Ask your administrator to share the models with everyone |
| "The email or password provided is incorrect. Please check for typos and try logging in again." | Go back, and click **Continue with Tockmox SSO**. If you did, ask your administrator to add an email address to your account |
| The cursor still blinks after five minutes | Tell your administrator that this browser may not trust the certificate |
| Chat shows someone else's name | Sign out inside the chat, and sign in again |

**Forgot your password?** Ask your administrator for a new link.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
