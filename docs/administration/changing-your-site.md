---
okf_version: "0.2"
type: HowTo
title: "Change a setting after the installation"
description: "Change your site on the built-in Git server, step by step: edit a file in the browser, get it approved, and check that it took effect."
tags: [site-repository, changes, approvals, forge, pull-request, models]
status: stable
generated:
  by: hand
  at: 2026-12-23
tockmox:
  classification: public
  audience: [operator]
---

# Change a setting after the installation

Your settings live in your site repository, on a Git server that Tockmox runs for you. This page shows how to change one in the browser. You need no Git commands.

**Every change on this page is approved before it takes effect:**

- **Are you the only administrator?** You approve your own change in the Tockmox console. You need no second account, so skip step 1, **unless the console is not running.** Then you need a second account to approve the repair, so do step 1.
- **Is there another administrator?** One of you asks for the change, and the other approves it. So every change made on this page gets a second look before it takes effect.

**Time:** about 20 minutes the first time, and about 10 after that. A test walk, which included making the second account, took 16 minutes. The rest is an estimate.

## Choose how to change it

| You want to | Use |
|---|---|
| Turn a whole capability on or off, such as monitoring | The Tockmox console: **Platform > Settings**. You click **Save**, and no second account is needed. See [changing a setting from the console](site-forge.md#changing-a-setting-from-the-console) |
| Add an inference node, or admit or promote a model in **AI > Models** | The Tockmox console: **Review and save** on that page, then **Save**. If the page offers only **Download it**, use this page |
| Change anything else, such as naming your first model | **This page** |
| Change many files, or work in your own editor | A clone on your computer: see [changing your site from a terminal](site-forge.md#changing-your-site). The approval is the same |

**Do you keep your site on your own Git server,** and not the built-in one? Then this page is not for you. Commit and push to `main` there, by that server's own rules.

## Before you begin

| What you need | How to check |
|---|---|
| The Git server's sign-in is connected | You did [this step](../deployment/install.md#connect-the-built-in-forges-sign-in) of the installation |
| Your own account, in the `tockmox-admins` group | You made it when you [signed in for the first time](../usage/getting-started.md#3-make-yourself-a-real-user--required) |
| Only if someone else approves: a second account in `tockmox-admins`, with a **different email address** | Step 1 makes it |
| A computer that trusts the certificate | `https://auth.YOUR_INTERNAL_DOMAIN/` opens with no warning |

**Replace `YOUR_INTERNAL_DOMAIN`** with your internal domain, everywhere on this page.

## 1. Get a second approver ... Once

**Skip this step if you are the only administrator and want to stay so.** A second approver is still worth having: somebody else reads your changes, and you are not the only way in. Once there is one, you can no longer approve your own changes.

**Did you make a second account earlier?** Then you have a second approver. Keep using it, or take it out of `tockmox-admins` **and** out of the `approvers` team on the Git server. [Removing an approver](identity.md#the-built-in-forge-sign-in-and-approvers) shows how.

**Is there another administrator who can approve your changes?** Ask them to do numbers 4 to 6 on their own computer. Then go to step 2.

1. Open a **private browser window**. Your normal window stays signed in as you.
2. In the private window, open `https://auth.YOUR_INTERNAL_DOMAIN/` and sign in as `akadmin`. Make a second account, such as `yourname-approver`. Follow [create your account](../usage/getting-started.md#create-your-account) and the two parts after it. Use **a different email address**, and add the account to `tockmox-admins`.
3. Sign out of `akadmin`: at the top right, click the picture with the small arrow, and select **Sign out current user**. **Do not skip this.** Otherwise the Git server signs you in as `akadmin`.
4. Open `https://forge.YOUR_INTERNAL_DOMAIN/`, still in the private window, and click **Sign in**.
5. Click **Sign in with authentik**, and sign in as the **second account**.
6. Open the user menu at the top right. It says **Signed in as** and the second account.

**Success condition:** the second account can open `https://forge.YOUR_INTERNAL_DOMAIN/tockmox/site`. Signing in once is what makes it an approver.

Keep the private window open. You need it in step 4.

## 2. Edit the file

Do this in your **normal** window, as yourself.

1. Open `https://forge.YOUR_INTERNAL_DOMAIN/tockmox/site`. If it asks, click **Sign in with authentik**, and use your usual account.
2. In the list, click **site/values**. It is one row. Then click the file. The ones you change most:

    | File | What it holds |
    |---|---|
    | `ai.yaml` | Models, the model gateway, chat and the Tockmox console |
    | `policy.yaml` | Network rules, such as which model servers may be reached |
    | `global.yaml` | What every part shares, such as your internal domain |

    The other files are named after the part they belong to.

3. Click the pencil above the text, **Edit file**.
4. Make your change. **The spaces at the start of a line matter.** Copy them exactly, and never use the Tab key. If the file already has the first line of what you are adding, such as `litellm:`, add to that part. A second one silently replaces the first.
5. Click **Preview changes**. Only the lines you meant to change are green or red.
6. Under **Commit changes**, write a few words about the change in the first box. Leave **Create a new branch for this commit and start a pull request** selected. A branch is a draft: nothing changes on your platform yet. The box below it has the draft's name. Remember it.
7. Click **Propose file change**.

**Do not write a password or a key in any of these files.** Everyone who can read the repository would see it, and it stays in the history. [Secrets](secrets.md#sealing-one) shows how to store one.

## 3. Ask for approval

You now see a page named **New pull request**, which compares your draft with `main`. A pull request is a request to put your draft into `main`.

1. Click the button **New pull request**. Check the title, and click **Create pull request**.
2. **Does your change need a second file?** Add it to the same request, before anyone approves:
    1. Open `https://forge.YOUR_INTERNAL_DOMAIN/tockmox/site` again.
    2. In the menu that says `main`, select your draft by its name.
    3. Edit the second file as in step 2. This time, select **Commit directly to** your draft, and not a new branch. Click **Commit changes**.

**Success condition:** your request is open, and its **Files changed** tab shows every file you meant to change, and no other.

## 4. Approve it

### If you are the only administrator

Approve it in the console. The Git server's own page refuses you, because you wrote the change.

1. Open `https://tockmox.YOUR_INTERNAL_DOMAIN/`, and select **Platform > Changes**. Your request is listed as opened by hand.
2. Click **Approve and apply**.
3. Read the change once more, and click **Approve and apply #** with its number. You may have to sign in again.

**Success condition:** the page says that it was merged. The console opened the same change again under a new number, so your own request says that it is closed. Go to step 5.

### If there is a second approver

You cannot approve your own request.

1. In the **private window**, as the second account, open `https://forge.YOUR_INTERNAL_DOMAIN/tockmox/site/pulls`, and click the request.
2. Click the **Files changed** tab, and read the change.
3. Click **Finish review** at the top right, although you have not started anything. A small window opens. Click **Approve**.
4. Click the **Conversation** tab, and scroll down to **Create merge commit**. Click it, and click **Create merge commit** again to confirm.

**Is that button red, with "(When checks succeed)" after its name?** Then the approval is missing. The line above it says `0 of 1 approvals granted`. Do number 3 first.

**Success condition:** the request says that it is merged. Your change is now in `main`.

## 5. Check that it took effect

ArgoCD applies the change by itself, usually within minutes.

1. On your workstation, run `kubectl -n argocd get applications`.
2. Look at the part you changed. `ai.yaml` belongs to `tockmox-ai`, `policy.yaml` to `tockmox-policy`, and so on. It may say `OutOfSync` or `Progressing` for a while.

**Right after the merge it still says `Synced` and `Healthy`, for up to five minutes,** because ArgoCD has not read the change yet. Wait until it has changed and come back, or check the thing you changed.

**Success condition:** what you changed works, and the part says `Synced` and `Healthy`.

**To undo a change,** make the opposite change in the same way.

<a id="example-add-your-first-model"></a>

## Example: add your first model

This is the whole path for one common change: chat works, but it has no model.

1. **Only if someone else approves your changes:** make sure that you have [a second approver](#1-get-a-second-approver--once).
2. Edit `site/values/ai.yaml` as in [step 2](#2-edit-the-file). Add the first block from [name your first model](../deployment/install.md#1e-name-your-first-model--required-for-chat), with your own values. **Keep the `api_key` line, although your server needs no key.** Save it as a new draft, and open the pull request.
3. **For a model server on your network,** edit `site/values/policy.yaml` in the **same** request, as in [step 3](#3-ask-for-approval), number 2. Add the second block from that page. Without it, chat messages time out.
4. [Approve it](#4-approve-it).
5. Wait five minutes, and then until `tockmox-ai` and `tockmox-policy` say `Synced` and `Healthy`.
6. As yourself, reload chat, select your model and ask it something.
7. [Let everyone see the model](../deployment/install.md#let-everyone-in-the-console-see-the-models). Until you do, only administrators see it.

**Success condition:** an answer appears and finishes.

**Do you use a hosted provider?** Its key has to be encrypted first, and the encrypted file goes into the folder `secrets/` in the same request. [Name your first model](../deployment/install.md#1e-name-your-first-model--required-for-chat) says what to add.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| The Git server shows the wrong account | The browser was still signed in as someone else | Sign out of the Git server **and** of `https://auth.YOUR_INTERNAL_DOMAIN/`, and sign in again. Or use a new private window |
| **Complete new account**, right after you sign in | The account has no email address in Authentik | Add one there as `akadmin`, and sign in to the Git server again |
| You are refused at sign-in | The account is not in `tockmox-admins` | Add it to the group, and sign in again |
| **Approve** is missing, or cannot be clicked | You are signed in as the person who made the request | As the only administrator, approve it in the console: **Platform > Changes**. Otherwise use the second account |
| **Create merge commit** is red, with "(When checks succeed)" | There is no approval yet, or the change was edited after it | Approve it, or approve it again, as the second account |
| The console says `you asked for #N, so someone else in the approvers team must approve it` | There is another approver, or the site wants two people for every change | Approve it with the other account |
| It is merged, but nothing changes | ArgoCD has not read it yet, or the file has a mistake | Wait ten minutes. Then run `kubectl -n argocd describe application tockmox-ai`, with the name of your part. Read the message under `Conditions` |

## Why it works this way

`main` is what your cluster runs. The Git server refuses a direct change to it, from anyone, and asks for one approval from an administrator who did not write the change. For an only administrator, the console opens the same change again under its own name, so that you can approve it. [The built-in site forge](site-forge.md#who-can-approve-a-change) explains the rule and its limits.

## What is not certified here

- A tester followed this page on a 0.9.0 release candidate, with a change in two files: a second model, and a line in `policy.yaml`. The names of the buttons were compared with that installation, which runs Forgejo 15.0.11.
- The approval in the console, for an only administrator, was run by a script in Chrome on a test installation of this release. No person has followed those steps yet.
- Nobody has followed the example "add your first model" as written here. Undoing a change was not tested either.

## Next

- [The built-in site forge](site-forge.md): how the Git server is set up and kept safe.
- [The AI plane](../usage/ai-plane.md): more ways to connect models.
- [Configuration](configuration.md): what you can change, and in which file.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
