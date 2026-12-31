# Applications you can switch on

Tockmox ships these applications. Each one is off until you turn it on, and each one needs Tockmox 0.10.0 or later.
Each one is new. Its page starts with a note that says what has been tested, and what has not.

| Application | What it does | License | Page |
|---|---|---|---|
| Actual Budget | Keeps your accounts and your budget, on your own machine. | MIT | [Actual Budget](actual/README.md) |
| Grocy | Keeps your stock, shopping lists, recipes and chores. | MIT | [Grocy](grocy/README.md) |
| SearXNG | A private web search page: it asks several search engines for you and shows the results on one page, with no account. | AGPL-3.0 | [SearXNG](searxng/README.md) |
| Tandoor | Keeps your recipes, plans your meals and writes your shopping list. | AGPL-3.0 with the Commons Clause (you may not sell it) | [Tandoor](tandoor/README.md) |
| Vaultwarden | A password manager that works with the Bitwarden apps and browser extensions. | AGPL-3.0 | [Vaultwarden](vaultwarden/README.md) |

To add an application that is not listed here, see [Adding an application](../docs/administration/adding-an-application.md).

## Images each one pulls

Each application's `recipe.yaml`, in its folder, lists the images it pulls, each with its digest.

- **Actual Budget:** `actualbudget/actual-server:26.12.0`, `python:3.14.11-slim`, `alpine/k8s:1.37.4`
- **Tandoor:** `vabene1111/recipes:2.7.12`, `ghcr.io/cloudnative-pg/postgresql:18.7-system-trixie`, `alpine/k8s:1.37.4`, `nginx/nginx-unprivileged:1.31.11-alpine`
- **Grocy:** `bbx0/grocy:4.8.1`
- **SearXNG:** `docker.io/searxng/searxng:2026.10.29-cff884f98`
- **Vaultwarden:** `vaultwarden/server:1.38.0-alpine`, `ghcr.io/cloudnative-pg/postgresql:18.7-system-trixie`, `alpine/k8s:1.37.4`

A site without internet access has to mirror these images itself. The `images.txt` file at the root of the repository does not list them all. It lists `alpine/k8s`, the CloudNativePG PostgreSQL image and `nginx-unprivileged`, but not the application images (the Actual Budget image, the Tandoor recipes image, the Grocy image, the SearXNG image or the Vaultwarden image).
