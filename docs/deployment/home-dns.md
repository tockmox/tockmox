---
okf_version: "0.2"
type: HowTo
title: "Make the names work at home"
description: "The one DNS record that Tockmox needs, and a way to try it without a domain."
tags: [dns, installation]
status: draft
generated:
  by: hand
  at: 2026-12-28
tockmox:
  classification: public
  audience: [operator]
---

# Make the names work at home

Each part of Tockmox has a name under one domain, such as `chat.int.example.com`. A DNS server turns a name into an address. This page gives it the one record that Tockmox needs, called a wildcard, because it answers for every name under your domain.

**The examples use** the domain `int.example.com` and the address `192.0.2.200`. Use your own domain, and the **first** of your free addresses.

| You have | Go to |
|---|---|
| A DNS server at home that you can change | [A DNS server at home](#a-dns-server-at-home) |
| Your own domain, and no such server | [A domain of your own, at a provider](#a-domain-of-your-own-at-a-provider) |
| Neither, and you want to try Tockmox | [Try Tockmox without a domain](#to-try-tockmox-without-a-domain) |
| A DNS server that takes no wildcard | [One record for each name](#one-record-for-each-name) |

## A DNS server at home

Find yours, and put in your own domain and address.

| DNS server | What to do | Checked against |
|---|---|---|
| **AdGuard Home** | On its web page, open **DNS rewrites**, and add one: domain `*.int.example.com`, answer `192.0.2.200` | Its [configuration page](https://adguard-dns.io/kb/adguard-home/configuration/), for the wildcard. The menu name was not checked |
| **Pi-hole,** version 6 | Follow [the steps below](#pi-hole). Its list of local records takes single names only | [Its documentation](https://docs.pi-hole.net/ftldns/configfile/), and not tried |
| **OPNsense,** with Unbound | Under **Services > Unbound DNS > Overrides**, add a host override: host `*`, domain `int.example.com`, type `A`, and the address | [Its documentation](https://docs.opnsense.org/manual/unbound.html) |
| **dnsmasq,** on a Linux computer | Follow [the steps below](#dnsmasq) | [Its manual](https://thekelleys.org.uk/dnsmasq/docs/dnsmasq-man.html), and tried with version 2.91, without Tockmox |
| **Another one,** or your router | Look for "wildcard" in its documentation. On a router, use its own settings page. If it has none, see [one record for each name](#one-record-for-each-name) | |

### Pi-hole

Do this on the computer that runs Pi-hole. The command in number 3 **replaces the whole list** of extra lines, so you save the list first.

1. Save what is there now, and look at it: `sudo pihole-FTL --config misc.dnsmasq_lines | tee "$HOME/pihole-lines-before.txt"`
2. Does it show `[]`? Then you have no earlier lines. Does it show anything else? Then keep every one of those lines in number 3.
3. Set the list. Each line stands in its own double quotes, with commas between them.

    **You had no earlier lines:**

    `sudo pihole-FTL --config misc.dnsmasq_lines '["address=/int.example.com/192.0.2.200","local=/int.example.com/"]'`

    **You had one,** in this example `address=/nas.example.org/192.0.2.9`. It comes first, and the two new ones after it:

    `sudo pihole-FTL --config misc.dnsmasq_lines '["address=/nas.example.org/192.0.2.9","address=/int.example.com/192.0.2.200","local=/int.example.com/"]'`

**Success condition:** `sudo pihole-FTL --config misc.dnsmasq_lines` shows your earlier lines **and** the two new ones, and other websites still open. A mistake in these lines can stop Pi-hole.

**To undo it,** run the command of number 3 with exactly the lines in `pihole-lines-before.txt`, each in double quotes. Use `'[]'` only if that file shows `[]`. Then compare: `sudo pihole-FTL --config misc.dnsmasq_lines | diff "$HOME/pihole-lines-before.txt" -` prints nothing.

**Pi-hole in Docker?** If your compose file sets `FTLCONF_misc_dnsmasq_lines`, add the two lines there, below the ones it has. Otherwise, run the commands inside the container. This was not checked.

### dnsmasq

Do this on the Linux computer that runs dnsmasq. **If it runs Pi-hole, use the part above.** You add a file of its own, and change no file that is there.

1. Write the two lines into a new file: `sudo mkdir -p /etc/dnsmasq.d && printf 'address=/int.example.com/192.0.2.200\nlocal=/int.example.com/\n' | sudo tee /etc/dnsmasq.d/tockmox.conf`
2. Check the file: `sudo dnsmasq --test --conf-file=/etc/dnsmasq.d/tockmox.conf`. It says `syntax check OK`. If not, correct the file before you go on.
3. Restart it: `sudo systemctl restart dnsmasq`
4. Ask it, with its own address in place of `192.0.2.53`: `nslookup test.int.example.com 192.0.2.53`

**Success condition:** the answer is `192.0.2.200`.

**No answer?** Then your dnsmasq may not read that folder. Debian and Ubuntu read it, although `/etc/dnsmasq.conf` does not say so. To turn it on elsewhere:

1. Look at what else is in the folder, because those files start to count too: `ls /etc/dnsmasq.d`. If you do not want one of them, stop here.
2. Keep a copy of the main file: `sudo cp -p /etc/dnsmasq.conf /etc/dnsmasq.conf.before-tockmox`
3. **Add** one line at its end. The `-a` is what keeps the rest of the file: `printf '\nconf-dir=/etc/dnsmasq.d/,*.conf\n' | sudo tee -a /etc/dnsmasq.conf`
4. Check everything: `sudo dnsmasq --test`. Then do numbers 3 and 4 above again.

**To undo it,** delete your own file, and restart: `sudo rm /etc/dnsmasq.d/tockmox.conf && sudo systemctl restart dnsmasq`. If you added the line to `/etc/dnsmasq.conf`, open that file and delete only that line.

**Give `local=` the same domain as `address=`,** and not the one above it, such as `example.com`. [Why](#if-the-console-says-sign-in-is-unavailable).

### Then use it everywhere

Your own computer **and** the machine with Tockmox must both ask this server. The usual way is to name it as the DNS server in your router's settings for DHCP. **Write down what stands there now,** so that you can put it back. Restart the machine after that change.

## A domain of your own, at a provider

If you own `example.com`, add the record where you manage that domain: name `*.int`, type `A`, and the address. The name works at once for every computer that uses the internet's DNS.

- **Anyone can look the address up.** It is an address inside your network, so nobody outside can open it. They can see that it exists.
- **Some routers hide such answers.** They drop a public name that leads to a private address, and call that "DNS rebind protection". If the test finds nothing, look for that setting, and allow your domain there.

This way was not tried with Tockmox at a provider. The tests used the way below, which works the same.

## To try Tockmox without a domain

A free public service, [`sslip.io`](https://nip.io/), answers for names that have an address in them. For the address `192.0.2.200`, use this as your domain, with hyphens in place of dots:

`192-0-2-200.sslip.io`

You add no record. **The test installations of 2026-12-27 on Debian, Ubuntu, Rocky Linux and openSUSE Leap used such a name.**

**Use it to try Tockmox, and your own domain for what you keep:**

- Its own page says that it is for development only, not for production. Someone else runs it. Without it, or without internet, your names stop working and nobody can sign in.
- The name holds the address. In the tests, Tockmox took the first of the free addresses, but no setting fixes that. If the installer shows another one, this name cannot be put right.
- These pages do not cover a change of the domain after the installation.
- The router setting of the section above can block it too.

## One record for each name

Some routers take single names only. Then add these nine, all with the same address:

`auth`, `tockmox`, `chat`, `llm`, `grafana`, `workflows`, `ntfy`, `docs` and `forge`, each followed by `.int.example.com`

**Use [the terminal guide](install-one-machine.md) then, and not the page in your browser.** The page tests a made-up name, which only a wildcard can answer, and it waits until that works. In the terminal guide, skip `test-dns` in step 7, and test each name as below.

Each application that you add later needs a record too.

## Test it

Test a made-up name, such as `test.int.example.com`. With one record for each name, test `auth.int.example.com`.

1. On your own computer: `nslookup test.int.example.com`
2. On the machine with Tockmox: `getent hosts test.int.example.com`

**Success condition:** both show `192.0.2.200`, which is your own address there.

A name that you tried before you added the record can stay unknown for some minutes, because computers remember that too.

### If only one computer finds the name

The other one asks a different DNS server. On the machine, `cat /etc/resolv.conf` names the server it asks. If that is not yours, write down the DNS server that your router gives out now. Then set yours in the router's settings for DHCP, restart the machine, and test again. **Fix this before you install.** If the machine cannot find the names, sign-in fails later.

### If the console says "Sign-in is unavailable"

This can happen although chat and the other pages work. Some DNS servers answer "no such name" when a program asks for the IPv6 address of a name that has only an IPv4 one. Some programs then give up. Up to 0.9.0 the console was one of them. From 0.9.1 it copes, so if you still see the message, first check that the machine finds the name, as above. Test it on your own computer, with your own domain: `nslookup -type=AAAA auth.int.example.com`

**Success condition:** the answer does not say `NXDOMAIN`. If it does, and you use dnsmasq or Pi-hole, look for the line `local=/int.example.com/`. It must name the same domain as the line with `address=`. A line for the domain above, such as `local=/example.com/`, causes this answer. If you need that one, keep it, and add the other. Tried with dnsmasq 2.91.

## What is not certified here

- **No recipe on this page was tried with Tockmox itself.** They come from the documentation of each product, read on 2026-12-28. The dnsmasq commands ran on a copy of its settings, without the restart. The Pi-hole commands have not run.
- [DNS in detail](../administration/external-integrations.md#dns-reference-unbound-on-the-firewall) has the reasons, and the setup that the maintainer uses.

## Next

[Install Tockmox from a page in your browser](install-in-your-browser.md#2-start-the-installer).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
