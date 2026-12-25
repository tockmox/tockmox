---
okf_version: "0.2"
type: HowTo
title: "Sign in for the first time"
description: "For the administrator, right after the installation: trust the certificate, create your account, open the Tockmox console, send a first chat message, and add your first user."
tags: [getting-started, first-hour, authentik, sso, open-webui, private-ca]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator]
---

# Sign in for the first time

This page is for you, the administrator, right after the [installation](../deployment/install.md). At the end you have your own account, a bookmark to the Tockmox console, a first chat message, and your first user.

**Setting up someone else's access?** Do this page first. Then send them to [start using Tockmox](getting-started-users.md), which is much shorter.

**Do steps 1 and 2 as soon as you can.** Until you finish step 2, anyone who can reach the address can make themselves the administrator.

**Time:** about 25 to 45 minutes. This is an estimate. A test walk by an automated tester took about 20.

## Before you begin

| What you need | How to check |
|---|---|
| The installation page, done at least as far as [create the administrator password now](../deployment/install.md#create-the-administrator-password-now) | You were sent here from there |
| A terminal with `kubectl` that reaches the cluster | `kubectl get nodes` |
| A browser on a computer that can open your Tockmox addresses | `dig +short auth.YOUR_INTERNAL_DOMAIN` prints an address |
| Your internal domain. **Replace `YOUR_INTERNAL_DOMAIN` with it, everywhere on this page** | It is in your settings, as `global.internalDomain` |
| A password manager, open | You create two passwords |

If you want to chat, you also need a model. You [named one](../deployment/install.md#1e-name-your-first-model--required-for-chat) during the installation. If not, see [if the model list is empty](#if-the-model-list-is-empty).

The line above each command says where to run it: **WORKSTATION** is where you use `kubectl`, and **CLIENT** is the computer you browse from. They can be the same computer. **BROWSER** marks steps in the browser.

## 1. Trust the CA ... Required

You are here: Install ✓ → **Trust certificate** → Create administrator → Create account → Open console → First chat → Add a user

Tockmox makes its own certificates. Your computer does not know them yet, so you tell it once to trust them.

**Do you use your own certificate issuer,** and not `tockmox-ca`? Then Tockmox's certificate is not the one to install. Skip numbers 2 to 6 below. If your browser still warns in step 2, install the certificate of **your** issuer instead: see [TLS and trust](../administration/tls-and-trust.md).

**Do not click past a browser warning instead.** Pages would open, but chat replies would never arrive, with no error to explain it.

1. Check that every address uses a certificate.

    **WORKSTATION**

    ```bash
    kubectl get ingress -A \
      -o jsonpath='{range .items[*]}{.spec.rules[0].host}{"\t"}{.spec.tls[*].secretName}{"\n"}{end}'
    ```

    **Success condition:** every line has a name in the second column. If one is empty, that address uses plain `http` and sign-in fails: see [TLS and trust](../administration/tls-and-trust.md#1-point-globalcertissuer-at-an-issuer--required).

2. Save the certificate to a file.

    **WORKSTATION**

    ```bash
    kubectl -n tockmox-platform get secret tockmox-ca-root \
      -o jsonpath='{.data.ca\.crt}' | base64 -d > tockmox-ca.crt
    ```

3. Get its fingerprint, and write it down: `openssl x509 -in tockmox-ca.crt -noout -subject -fingerprint -sha256`. The first line names `Tockmox local CA`. The fingerprint is how you recognise the same certificate on another computer.

4. If you browse on a different computer, copy `tockmox-ca.crt` to it.

5. On the computer you browse from, install it for your system:

    | System | What to do, in the folder with the file |
    |---|---|
    | **macOS** (Safari, Chrome) | Run `security add-trusted-cert -r trustRoot -k "$HOME/Library/Keychains/login.keychain-db" tockmox-ca.crt`, and enter your password |
    | **Windows** (Edge, Chrome) | In PowerShell, run `Import-Certificate -FilePath .\tockmox-ca.crt -CertStoreLocation Cert:\CurrentUser\Root`, and confirm |
    | **Debian or Ubuntu** | Run `sudo cp tockmox-ca.crt /usr/local/share/ca-certificates/tockmox-ca.crt`, then `sudo update-ca-certificates` |
    | **Fedora, RHEL or Rocky** | Run `sudo cp tockmox-ca.crt /etc/pki/ca-trust/source/anchors/tockmox-ca.crt`, then `sudo update-ca-trust` |
    | **Chrome or Chromium on Linux**, as well as the line above | Do the four steps in [Chrome on Linux](#chrome-on-linux) below |
    | **Firefox**, on any system, as well | In **Settings > Privacy & Security > Certificates**, click **View Certificates**, then **Authorities > Import**. Choose the file, and select the box to trust it for websites |

    [TLS and trust](../administration/tls-and-trust.md#4-install-the-ca-on-this-machine--conditional) has the details, and how to remove it again.

6. Quit the browser completely, and open it again.

7. Test it.

    **CLIENT**

    ```bash
    export INTERNAL_DOMAIN=YOUR_INTERNAL_DOMAIN
    curl -sS -o /dev/null -w '%{http_code} %{ssl_verify_result}\n' \
      "https://grafana.$INTERNAL_DOMAIN/"
    ```

**Success condition:** the **second** number is `0`. That means your computer trusts the certificate. The first number is usually `302`, because Grafana sends you to the sign-in page, or `200`. It can be `503` while Grafana is still starting. On a Mac this command can fail although the browser is fine, because some versions of `curl` do not use the Mac's own list. In that case, the next step is the test: the page opens with no warning.

### Chrome on Linux

Chrome on Linux keeps its own list of certificates, so it needs these steps too. Run them as yourself, without `sudo`, in the folder with the file.

1. Install the tool that edits the list. On Debian or Ubuntu: `sudo apt-get install -y libnss3-tools`. On Fedora, RHEL or Rocky: `sudo dnf install -y nss-tools`.
2. See whether you have a list: `ls "$HOME/.pki/nssdb/cert9.db"`.

    **Only if it says `No such file or directory`,** make an empty one. This is normal on a computer where Chrome has not run yet: `mkdir -p "$HOME/.pki/nssdb" && certutil -d "sql:$HOME/.pki/nssdb" -N --empty-password`

3. Add the certificate: `certutil -d "sql:$HOME/.pki/nssdb" -A -t "C,," -n "Tockmox local CA" -i tockmox-ca.crt`
4. Check it: `certutil -d "sql:$HOME/.pki/nssdb" -L`

**Success condition:** the list has `Tockmox local CA`. If number 3 says `SEC_ERROR_BAD_DATABASE`, there is no list yet: do number 2.

Then go on with number 6 above: quit the browser completely, and open it again.

## 2. Bootstrap Authentik ... Required

You are here: Install ✓ → Trust certificate ✓ → **Create administrator** → Create account → Open console → First chat → Add a user

Authentik is the sign-in service. Everyone uses it to sign in to Tockmox. Its administrator is called `akadmin`.

**YOU SUPPLY:** a strong password, and an email address that no other user will have.

**BROWSER**

1. Open `https://auth.YOUR_INTERNAL_DOMAIN/`. The other applications open from here, so this is the address to remember for now. A page opens with the title **Welcome to authentik!**
2. In **Email**, enter the email address.
3. In **Password** and **Password (repeat)**, enter the password. **Save it in your password manager now.** This account can lock you out of everything else.
4. Leave **Base URL** as it is. It is the address you just opened.
5. Click **Continue**.

**Success condition:** you are signed in, and there is an **Admin interface** button at the top right. In a narrow window it reads **Admin**.

The page also says **No Applications available**, with a button **Create a new application**. This is normal, and nothing is broken: `akadmin` manages users and has no applications of its own. Do not click the button. Your own account gets them in step 3.

**Did the installation page send you here? Go back to it now,** and continue with [the readiness bar](../deployment/install.md#the-readiness-bar). When it is finished, come back for step 3.

<a id="if-setup-does-not-appear--conditional"></a>

### If you see a sign-in page instead ... Conditional

**If you see a normal sign-in page and not "Welcome to authentik!", and you did not set the password yourself, stop.** Someone else may have done it first and may control your sign-in service. Find out who before you add any user.

Tockmox never sets this password. To check, list what its Secret holds. The command prints names, not values:

**WORKSTATION**

```bash
kubectl -n tockmox-authentik get secret tockmox-authentik \
  -o go-template='{{range $k, $v := .data}}{{$k}}{{"\n"}}{{end}}'
```

**Success condition:** it lists `AUTHENTIK_SECRET_KEY` and `AUTHENTIK_POSTGRESQL__PASSWORD`, and nothing else. Then a person set the password on the setup screen, and not Tockmox.

## 3. Make yourself a real user ... Required

You are here: Install ✓ → Trust certificate ✓ → Create administrator ✓ → **Create account** → Open console → First chat → Add a user

Create your own account and use it every day. Keep `akadmin` for managing users, and for emergencies.

**YOU SUPPLY:** a username, an email address and a password. The email address must be one that **no other user has**, `akadmin` included. It does not have to receive mail.

### Create your account

**BROWSER**

1. At the top right, click **Admin interface**. A menu opens on the left.
2. In the left menu, select **Directory > Users**. The list of users opens.
3. Click **New User**.
4. Select **Internal User**. If the next screen does not open by itself, click **Next**.
5. In **Username**, enter your username.
6. In **Display Name**, enter your name. Chat greets you with it. If you leave it empty, chat uses your email address.
7. In **Email Address**, enter your email address. Authentik calls it optional, but chat sign-in fails without it. If two people share an address, chat gives them one account.
8. Leave **Active** and **Path** as they are.
9. Click **Create**. The window closes, and you are in the list.

### Set your password

1. In the list, click your username. Your page opens on the **Overview** tab.
2. In the **User Info** card, under **Recovery**, click **Set password**.
3. In **New Password**, enter your password, and save it in your password manager.
4. Click **Set Password**.

### Make your account an administrator

The group decides what someone can open. A person in neither group cannot open any of these.

| Group | Tockmox console | Grafana | Open WebUI | Argo Workflows |
|---|---|---|---|---|
| `tockmox-admins` | Yes | Admin | admin | Full workflow control |
| `tockmox-users` | No | Viewer | user | Read-only |

1. Stay on your own page, and click the **Groups** tab. If you left it, click your username in the list again.
2. Click **Add to existing group**.
3. Beside **Groups to add**, click **+**. A list of groups opens.
4. Select the checkbox for `tockmox-admins`.
5. Click **Confirm**, then click **Add Group**. The tab now lists `tockmox-admins`.

### Switch to your own account

1. At the top right, click the picture with the small arrow, and select **Sign out current user**.
2. Open `https://auth.YOUR_INTERNAL_DOMAIN/` again.
3. Sign in with **your own** username and password.

**Success condition:** you see a page of tiles, one of them named **Tockmox**, and there is **no** **Admin interface** button. You are now yourself, and you stay signed in as yourself from here on.

### If something looks wrong

| What you see | Why | What to do |
|---|---|---|
| **Next** is greyed out | No user type is selected | Select **Internal User** |
| Your account is not in the list, or a list is empty | It has not loaded yet | Click **Refresh** |
| You cannot find where to set the password | **Credentials / Tokens** is for tokens and sign-in devices | Use **Set password** on the **Overview** tab |
| You are signed in, but there are no tiles | Your account is in neither group, or the tiles are still being set up | Sign in as `akadmin` and check the **Groups** tab. Right after the installation, wait a few minutes |

<a id="4-open-the-tockmox-console--required"></a>

## 4. Open the Tockmox console, and bookmark it ... Required

You are here: Install ✓ → Trust certificate ✓ → Create administrator ✓ → Create account ✓ → **Open console** → First chat → Add a user

The Tockmox console is your starting point. It shows how the platform is doing, and it opens the other applications.

**BROWSER**

1. On the page of tiles, click **Tockmox**. The console opens in a new tab and signs you in.
2. Bookmark this page. **Start here from now on.**

**Success condition:** Home opens, with your name at the top right. It says one of these:

| Home says | What it means |
|---|---|
| **Your platform is up and running.** One thing left to set up: an off-site copy of your site's settings. | All is well. This is normal on a new installation. You can [set up the copy](../deployment/install.md#optional-keep-a-copy-of-your-site-repository-elsewhere) later |
| The same, with **a model for chat** in the list | You have not named a model yet, so chat cannot answer. See [if the model list is empty](#if-the-model-list-is-empty) |
| **Everything is running.** | All is well |
| The name of a part, and what is wrong with it | Click the name to see more. In the first hour, a part may still be starting |

The menu at the top has **Home**, **Status**, **AI** and **Platform**.

One thing looks like a fault, and is not:

| Where | What you see | Why |
|---|---|---|
| **AI > Models** | "No inference node is recorded", 0 local models and "Catalog (0 entries)", although chat answers | That page lists the computers and models that you have **registered in the console**. A local model that you named by hand in `ai.yaml` works, and is not on that list. You do not have to register it. **Chat is the test of your model, not this page** |

**Help > Documentation** and **Help for this page** open the public repository on GitHub until you [publish the documentation](../deployment/install.md#publish-the-product-documentation) on your own cluster. Without internet access, read it in the folder `docs/` of your clone until then.

### If the console does not open

Run `kubectl -n tockmox-ai get pods`, and look at the pod with `tockmox-ui` in its name.

| What you see | Why | What to do |
|---|---|---|
| The page says `no available server`, and the pod is **not** `Running` | The console has not started | Look at the pod's `STATUS`. For `ImagePullBackOff` or `ErrImagePull`, see [a pod cannot get its image](../deployment/install.md#a-pod-cannot-get-its-image). For `ContainerCreating` or `Pending`, wait ten minutes. For anything else, see [if something fails](../deployment/install.md#if-something-fails) |
| There is no such pod | The console is turned off, or has not been installed yet | Wait ten minutes. Then see the last lines of this part |
| It says that sign-in is unavailable | The cluster cannot find your sign-in address | See [DNS](../administration/identity.md#dns-one-requirement-worth-knowing) |

**You do not have to wait for it.** Go on to step 5, and open chat from the page of tiles at `https://auth.YOUR_INTERNAL_DOMAIN/` instead: click **Open WebUI**. Come back for the bookmark when the console runs.

**If your site has no Tockmox console,** because it was turned off or made before 0.9.0, start from the Authentik tiles instead. You can [turn it on](../administration/tockmox-ui.md#turn-it-off-or-set-it-up-by-hand).

<a id="4-sign-in-to-the-chat-console--required"></a>

## 5. Send a message ... Required

You are here: Install ✓ → Trust certificate ✓ → Create administrator ✓ → Create account ✓ → Open console ✓ → **First chat** → Add a user

**BROWSER**

1. On Home in the Tockmox console, click **Chat**. Chat is an application named Open WebUI. If the console is not running, click the **Open WebUI** tile in Authentik.
2. If a sign-in page opens, click **Continue with Tockmox SSO**. Do not use the email and password fields. Accounts made there are separate, and do not get your group's access.
3. If a **What's New** window opens, click **Okay, Let's Go!** at the bottom. It shows the release notes of the chat application, and only administrators see it.
4. Check the model. Its name is in the message box, at the bottom right. If you have only one, it is already selected. Click the name to choose another.
5. Enter a question, and press Enter. **The first answer can take a few minutes,** because the model server may have to load the model first. A blinking cursor is normal while you wait.

![A first reply, served by a local model through the gateway](../assets/getting-started/chat-first-reply.jpg)

**Success condition:** an answer appears and finishes.

| What you see | Why | What to do |
|---|---|---|
| An error with `The api_key client option must be set` | Your model has no `api_key` line. The model gateway needs one, even for a server that asks for no key | Add `api_key: no-auth` under the model's `litellm_params`, in `ai.yaml`, as in [name your first model](../deployment/install.md#1e-name-your-first-model--required-for-chat). [Change a setting after the installation](../administration/changing-your-site.md) shows how |
| The message times out | The gateway may not reach your model server | Check that the address and port of the server are in `policy.yaml`: see [name your first model](../deployment/install.md#1e-name-your-first-model--required-for-chat), number 2 |
| The cursor still blinks after five minutes | The browser does not trust the certificate | Do [step 1](#1-trust-the-ca--required) on this computer, for this browser. [Why nothing says so](../administration/tls-and-trust.md#clicking-through-the-browser-warning-is-not-a-workaround) |
| Chat greets you as someone else | Chat keeps its own sign-in. Signing out of Authentik does not end it | Sign out inside chat, then sign in again. Or use a private window |
| "The email or password provided is incorrect. Please check for typos and try logging in again." | Your account has no email address. The password is not the problem | Sign in to Authentik as `akadmin`, and add the address |
| An error about a certificate, after you signed in | The cluster itself does not trust the certificate | See [troubleshooting](../operations/troubleshooting.md#sso-login-dies-at-the-token-step-with-a-certificate-verify-failure) |
| A "not found" page, or "client unknown" | The sign-in service is still being set up | Wait a few minutes |

### If the model list is empty

Chat works, but it has no model yet. [Name your first model](../deployment/install.md#1e-name-your-first-model--required-for-chat) shows what to add. The setting is `litellm.proxy_config.model_list`, in your site's `ai.yaml`. **It is not `modelGateway`,** which accepts a model list and silently ignores it.

**If you already published your site on the built-in Git server,** this change is a pull request that needs an approval. If you are the only administrator, you approve it yourself in the Tockmox console. The console cannot write the first model for you. [Add your first model](../administration/changing-your-site.md#example-add-your-first-model) takes you through all of it: the change, the approval and the check. Allow about 20 minutes.

**If only other people have an empty list,** [let everyone see the models](../deployment/install.md#let-everyone-in-the-console-see-the-models).

## 6. Prepare other people's devices ... Before your first user

Your own computer trusts the certificate. Everyone else's shows a warning until you do the same there. Do this before you invite someone, so that a warning is not the first thing they see.

1. Copy `tockmox-ca.crt` to the device in a way you trust, such as a USB drive. The file is not secret, but **anyone who can swap it can pretend to be any website.**
2. Compare its fingerprint with the one you wrote down in step 1.
3. Install it with the table in [step 1](#1-trust-the-ca--required), number 5. Quit the browser, and open it again.
4. Open `https://auth.YOUR_INTERNAL_DOMAIN/` on that device.

**Success condition:** the sign-in page opens with no warning.

Tell people what you installed. Their device now trusts every certificate that your Tockmox makes. These pages do not cover phones and tablets yet.

## 7. Add your first user

You are here: Install ✓ → Trust certificate ✓ → Create administrator ✓ → Create account ✓ → Open console ✓ → First chat ✓ → **Add a user**

Managing users is the one job that needs `akadmin`.

**YOU SUPPLY:** the person's name, and an email address that nobody else has here.

**BROWSER**

1. Open a **private window**, so that you stay signed in as yourself in the normal one.
2. Open `https://auth.YOUR_INTERNAL_DOMAIN/`, and sign in as `akadmin`.
3. Create the account as in [create your account](#create-your-account), with the person's username, name and email address.
4. In the list, click their username, and then the **Groups** tab. Add them to **`tockmox-users`**, not to `tockmox-admins`.
5. Click the **Overview** tab. In the **User Info** card, under **Recovery**, click **Create recovery link**. Leave the duration as it is, one day, and click **Create link**. The link is copied.

    The person uses it to choose their own password, so you never know it. **Anyone who has the link can take over the account,** so send it privately.

6. Close the private window.

Then send the person four things:

- the link;
- **their username,** exactly as you entered it. They need it to sign in;
- your address, `https://auth.YOUR_INTERNAL_DOMAIN/`;
- the page [start using Tockmox](getting-started-users.md).

**Success condition:** the person signs in, opens chat, and sees at least one model. If they see none, [let everyone see the models](../deployment/install.md#let-everyone-in-the-console-see-the-models).

**To remove someone,** take them out of their group, or deactivate the account in Authentik. Applications they have open can keep working until that sign-in ends: see [day-to-day administration](../administration/identity.md#day-to-day-administration).

## Good to know

**Your question did not go straight to the model.** It went through the model gateway, which holds the passwords for your models. Chat has only a limited key, so someone who breaks into chat does not reach your model server. See [the console's key](../administration/secrets.md#the-consoles-model-gateway-key-is-a-post-install-step).

**You do not see other people's chats, unless you turn that on.** The chat keeps them closed to administrators, but it is not a wall. Tell your users which you chose. See [what a chat administrator can see](../administration/identity.md#what-a-chat-administrator-can-see-of-other-peoples-chats).

**Each application keeps its own sign-in.** Signing out of Authentik does not sign you out of chat or Grafana. On a shared computer, sign out of each one, or use a private window. See [signing out](../administration/identity.md#signing-out).

**Change settings in your site repository, not in the cluster.** ArgoCD puts a change made in the cluster back. See [change a setting after the installation](../administration/changing-your-site.md).

**When something looks wrong,** open **Status** in the Tockmox console first. Then see [troubleshooting](../operations/troubleshooting.md).

## Next

| I want to | Go to |
|---|---|
| See the dashboards | On Home in the Tockmox console, click **Grafana** |
| Get alerts on my phone | [Subscribe a device](../deployment/install.md#subscribe-a-device-or-every-alert-reaches-nobody) |
| Prove that my backups work | [Backup and restore](../operations/backup-restore.md) |
| Change a setting | [Change a setting after the installation](../administration/changing-your-site.md) |
| Add or change a model | [The same page](../administration/changing-your-site.md#example-add-your-first-model), and [the AI plane](ai-plane.md#point-the-console-at-the-gateway) for more choices |
| Turn off what I do not need | [Capabilities](../administration/capabilities.md) |
| Add my own application | [Adding an application](../administration/adding-an-application.md) |
| Know the routine work | [Day-2 operations](../operations/day-2.md) |

## History and corrections

Nothing here is needed to finish the page.

- **2026-12-23, later:** a tester who knew nothing about Tockmox followed the page on clean machines. The certificate steps for Chrome on Linux, the help for a console that does not start, the missing `api_key` line and the username for a new user come from that walk.
- **2026-12-23:** the page was rewritten after an administrator followed it on 0.9.0-rc3 and got stuck at a missing click on **Admin interface**. That walk also showed that a new user **does** appear in the list at once, which the page had denied, and that chat opens on a **What's New** window. The measurements that were here are in [identity](../administration/identity.md#day-to-day-administration).
- **2026-09-01:** the page once said that the first password came from the `tockmox-authentik` Secret. It never did.

## What is not certified here

- The steps in Authentik were checked on 2026-12-23 against the source of version 2026.8.7. If this release installs a newer one, a name on the screen may differ. Creating a user, setting a password, joining a group and signing in to chat were done on a 0.9.0-rc3 installation, with an earlier version of this page.
- Creating a recovery link, and a new user's first sign-in with it, were done on a 0.9.0 release candidate.
- **Not yet done on an installation, as written here:** installing the certificate on Windows, macOS, Fedora or in Firefox. The steps for Chrome on Linux were run on Ubuntu, in parts.
- The picture was taken on 2026-08-19, on a new installation.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
