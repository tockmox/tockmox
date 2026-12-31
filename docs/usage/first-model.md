---
okf_version: "0.2"
type: HowTo
title: "Start a small model for chat"
description: "Start one small model on a computer you have, and let Tockmox reach it."
tags: [model, chat]
status: draft
generated:
  by: hand
  at: 2026-12-28
tockmox:
  classification: public
  audience: [operator]
---

# Start a small model for chat

Chat needs a model, and Tockmox includes none. This page starts a small one on a computer you have, with one free program, LM Studio. Allow about ten minutes, plus the download. That is an estimate.

**Which computer?** One with 16 GB of memory or more that stays on while you chat, such as a recent Mac or a computer with a graphics card. **Not** the machine for Tockmox: that one has other work. Reserve the computer's address in your router, because Tockmox finds it by its address.

1. Install [LM Studio](https://lmstudio.ai/download), and open it. On a Mac, it needs an Apple chip.
2. Open the **Discover** tab, search for `qwen/qwen3.5-4b`, and download it. It is about 3.75 GB. If it offers several versions, take a 4-bit one. You do not have to load the model yourself: LM Studio does that when the first question comes.
3. Open the **Developer** tab, and its **Server Settings**. Turn on **Serve on Local Network**. Without it, the model answers only on its own computer, and Tockmox cannot reach it.
4. Turn on the switch **Start server**. If the computer asks whether to allow connections, allow them on your own network only.
5. Open the app's settings (Cmd or Ctrl, and the comma), and let the server run when you log in. Otherwise chat has no model after a restart.

**Check it from another computer.** Open this address in a browser, with the address of the model's computer in place of `192.0.2.10`: `http://192.0.2.10:1234/v1/models`

**Success condition:** you see a few lines of text with the model's name in them. **Does it not open?** Then the switch in number 3 is off, a firewall blocks the port, or the address is not right.

**Give this to Tockmox:** the same address, without `/models` at the end, such as `http://192.0.2.10:1234/v1`. The [page in your browser](../deployment/install-in-your-browser.md#3-answer-four-questions) asks for it.

**Good to know:**

- **Anyone on your network can use this model,** because the server asks for no key. Do not open the port to the internet. LM Studio can ask for one, with **Require Authentication**, but the page in your browser cannot send it. With a key, use [the long page](../deployment/install.md#1e-name-your-first-model--required-for-chat).
- **The first answer can take longer,** while the model loads.
- **A small model makes more mistakes** than a large one. It is right for a first try. [Change models later](ai-plane.md).
- **Tockmox was not tested with this program and this model.** The steps come from LM Studio's documentation, read on 2026-12-28.

## Next

[Prepare the machine for Tockmox](../deployment/one-machine.md), or, if you did, [install Tockmox](../deployment/install-in-your-browser.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
