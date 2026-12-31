---
okf_version: "0.2"
type: HowTo
title: "Trust the certificate and create the administrator"
description: "One stop during the installation: make your computer trust the certificate Tockmox made, and create the first administrator before anyone else can."
tags: [installation, first-hour, certificate, private-ca, authentik, administrator]
status: stable
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Trust the certificate and create the administrator

You come here from the installation, when `tockmox-identity` is `Healthy`. Then you go back and finish it.

**Do both steps as soon as you can.** Until you finish step 2, anyone who can reach the address can make themselves the administrator.

## Before you begin

| What you need | How to check |
|---|---|
| `kubectl`, **only if you installed in the terminal.** The page in your browser gives you the certificate itself | `kubectl config current-context` names your cluster, and `kubectl get nodes` lists its machines |
| A browser on a computer that can open your Tockmox addresses | `dig +short auth.YOUR_INTERNAL_DOMAIN` prints an address |
| Your internal domain. **Replace `YOUR_INTERNAL_DOMAIN` with it, everywhere on this page** | It is in your settings, as `global.internalDomain` |
| A password manager, open | You create one password |

The line above each command says where to run it: **WORKSTATION** is where you use `kubectl`, and **CLIENT** is the computer you browse from. They can be the same computer. **BROWSER** marks steps in the browser.

## 1. Trust the certificate

Tockmox makes its own certificates. Your computer does not know them yet, so you tell it once to trust them.

**This is real trust.** Whoever controls your cluster can then make certificates that this computer accepts, for any website. Install it only on computers that use your Tockmox, and remove it when you stop.

**Do you use your own certificate issuer,** and not `tockmox-ca`? Then Tockmox's certificate is not the one to install. Skip numbers 2 to 6 below. If your browser still warns in step 2, install the certificate of **your** issuer instead: see [TLS and trust](../administration/tls-and-trust.md).

**Do not click past a browser warning instead.** Pages would open, but chat replies would never arrive, with no error to explain it.

**Do you come from the page in your browser?** You have the file `tockmox-ca.crt` already: the installer took it from the same place as number 2 does. Start at number 4.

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

## 2. Create the administrator

Authentik is the sign-in service. Everyone uses it to sign in to Tockmox. Its administrator is called `akadmin`.

**YOU SUPPLY:** a strong password, and an email address that no other user will have.

**BROWSER**

1. Open `https://auth.YOUR_INTERNAL_DOMAIN/`. The other applications open from here, so this is the address to remember for now. A page opens with the title **Welcome to authentik!**
2. In **Email**, enter the email address.
3. In **Password** and **Password (repeat)**, enter the password. **Save it in your password manager now.** This account can lock you out of everything else.
4. Leave **Base URL** as it is. It is the address you just opened.
5. Click **Continue**.

**Success condition:** you are signed in, and there is an **Admin interface** button at the top right. In a narrow window it reads **Admin**.

The page also says **No Applications available**, with a button **Create a new application**. This is normal, and nothing is broken: `akadmin` manages users and has no applications of its own. Do not click the button. Your own account gets them when you [sign in for the first time](../usage/getting-started.md).

### If you see a sign-in page instead of the welcome page

**If you see a normal sign-in page and not "Welcome to authentik!", and you did not set the password yourself, stop.** Someone else may have done it first and may control your sign-in service. Find out who before you add any user.

Tockmox never sets this password. To check, list what its Secret holds. The command prints names, not values. **No `kubectl` on your computer?** Run it on the machine with Tockmox, and write `sudo /usr/local/bin/k3s kubectl` in place of `kubectl`:

**WORKSTATION**

```bash
kubectl -n tockmox-authentik get secret tockmox-authentik \
  -o go-template='{{range $k, $v := .data}}{{$k}}{{"\n"}}{{end}}'
```

**Success condition:** it lists `AUTHENTIK_SECRET_KEY` and `AUTHENTIK_POSTGRESQL__PASSWORD`, and nothing else. Then a person set the password on the setup screen, and not Tockmox.

## What is not certified here

- The setup screen was checked on 2026-12-23 against the source of Authentik 2026.8.7. If this release installs a newer one, a name on the screen may differ.
- **Not yet done on an installation, as written here:** installing the certificate on Windows, macOS, Fedora or in Firefox. The steps for Chrome on Linux were run on Ubuntu, in parts.

## Next

**Go back to the installation,** and continue where you left it: the page in your browser, [step 9 of the short path](install-one-machine.md#wait-until-everything-is-ready), or [the readiness bar](install.md#the-readiness-bar) on the long page. When it is finished, [sign in for the first time](../usage/getting-started.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
