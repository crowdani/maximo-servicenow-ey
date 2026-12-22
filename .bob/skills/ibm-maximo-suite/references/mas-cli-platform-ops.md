# Maximo — the `mas` CLI: provision, install & operate the MAS platform (reference)

The **MAS CLI** (`mas` in the container, `mas-cli` standalone) is the
**platform/operations** tool for IBM Maximo Application Suite on OpenShift — a
*different layer* from the REST/JSON API and automation scripting (which work
*inside* a running instance). The CLI **stands up and manages the instance
itself**: provision the cluster → install MAS + apps → configure → update /
upgrade → back up / restore → mirror images for airgap → debug → uninstall.

> **This is the answer to "I have no Maximo environment."** For a pre-sales demo
> the fastest real path is `provision-roks` (or AWS/FYRE) → `install`. If you
> can't stand one up in time, fall back to **mock-only** (SKILL.md §9) and load
> the same JSON shapes later. Provisioning a 3-node ROKS cluster takes ~1h and a
> MAS+Manage install another ~2–3h (it runs as a Tekton pipeline *inside* the
> cluster — the CLI just prepares it and hands you a console URL to watch).

> **Golden rule — the CLI acts on the currently-connected cluster.** Run
> `oc login` first (or let the interactive install prompt for server URL + token).
> Mount your home dir (`-v ~:/mnt/home`) so it can read the license/config files.
> Every interactive `install` ends by printing the **exact non-interactive
> command** to repeat it — capture that for the recipe/runbook.

---

## How to run it — two flavours

| Flavour | Command | Notes |
|---------|---------|-------|
| **Container image** (full function) | `docker\|podman run -ti --rm -v ~:/mnt/home --pull always quay.io/ibmmas/cli mas <cmd>` | everything; ships `oc`, `ansible`, the `ibm.mas_devops` collection |
| **Standalone (uv)** (2026+, subset) | `uvx mas-cli <cmd>` (ephemeral) · `uv tool install mas-cli` then `mas-cli <cmd>` | install/update/upgrade/uninstall/backup/restore/mirror/must-gather. **Not** yet: mirror-redhat-images, configure-airgap, setup/teardown-registry, configtool-oidc, provision-* |

Pin a version with a tag (`quay.io/ibmmas/cli:<ver>` or `mas-cli@<ver>`). The
engine is Ansible (`ibm.mas_devops`, open source) — advanced users can drive the
roles directly; the CLI is the managed front end. Add `--no-confirm` for
non-interactive/CI; omit required flags to drop into interactive prompts.

## Prerequisites (gather before you start)

- **IBM entitlement key** — from the [Container Software Library](https://myibm.ibm.com/products-services/containerlibrary) (env `IBM_ENTITLEMENT_KEY`).
- **MAS license file** — `entitlement.lic` from the IBM License Key Center (AppPoint; Host ID Type = Ethernet Address, Port 27000). Place in `~`.
- **OpenShift cluster** — bring your own, or provision one (below). Needs **RWO + RWX** storage classes.
- **Catalog version** — the curated **IBM Maximo Operator Catalog** snapshot (e.g. `v9-260527-amd64`). Pick from the catalog directory; the CLI keeps a ~4-month rolling window. Align OCP + Red Hat catalogs + MAS catalog + CLI version (see "static versioning" below).

---

## Command catalog

| Command | Purpose |
|---------|---------|
| `mas provision-roks` / `provision-aws` / `provision-fyre` | provision an OpenShift cluster (IBM Cloud ROKS / AWS IPI / IBM DevIT FYRE) |
| `mas pre-install` | (MAS 9.2+) set up RBAC when the installer lacks cluster-admin — for `cluster`/`namespaced` admin modes |
| `mas install` | install MAS core + selected apps + dependencies (the main event) |
| `mas aiservice-install` | standalone AI Service (9.1.x+) install |
| `mas update` | apply security/bug fixes — move to a newer **catalog** within the same channel |
| `mas upgrade` | switch a MAS instance to a new **subscription channel** (feature release, n-1) |
| `mas backup` / `mas restore` | Tekton-pipeline backup/restore (MAS 9.1.x; Manage app supported) |
| `mas mirror-images` / `mirror-redhat-images` | mirror images to a private registry (airgap/disconnected) |
| `mas configure-airgap` | point the cluster at the private registry (IDMS); `--setup-redhat-catalogs` for DRO/Grafana |
| `mas setup-registry` / `teardown-registry` | deploy/remove an in-cluster Docker registry (port 32500) |
| `mas uninstall` | remove a MAS instance and (optionally) shared dependencies |
| `mas must-gather` | collect diagnostics into an archive for support |
| `mas debug` | `coredump` / `threaddump` / `haproxy-logging` from Liberty pods |
| `mas configtool-oidc` | OIDC configuration tooling |

---

## Provision a cluster (example: ROKS)

```bash
export IBMCLOUD_APIKEY=xxx
docker run -e IBMCLOUD_APIKEY -ti --rm --pull always quay.io/ibmmas/cli mas provision-roks \
  -r mas-development -c mas-prod-cluster -v 4.15_openshift \
  --worker-count 3 --worker-flavor b3c.16x64 --worker-zone dal10 --no-confirm
```
MAS needs **≥3 workers**, **≥8 vCPU / 32 GB** each. GPU workers only for AI/ML
apps (Predict, Visual Inspection). ROKS storage classes: `ibmc-block-gold` (RWO),
`ibmc-file-gold-gid` (RWX). **ROKS can't do airgap/IDMS** — use AWS/other for
disconnected.

## Install MAS

Interactive: `mas install` and follow the prompts. The flow covers: connect +
choose catalog + accept license → storage classes (RWO/RWX) → license file +
entitlement key + contact → **instance ID / workspace ID / display name /
operational mode (prod|non-prod)** → domain & certificate (custom domain + DNS
for Cloudflare/IBM CIS/Route 53, LetsEncrypt or self-signed) → advanced (SSO,
admin mode, routing) → **application selection** → per-app config → databases
(in-cluster Mongo/Db2 or BYO) → integrations (Grafana, additional CR configs) →
pod templates (Burstable/BestEffort/Guaranteed) → review.

Non-interactive (the form the interactive run prints back to you):
```bash
docker run -e IBM_ENTITLEMENT_KEY -e SUPERUSER_PASSWORD -ti --rm -v ~:/mnt/home quay.io/ibmmas/cli bash -c "
  oc login --token=sha256~xxxx --server=https://xxx &&
  mas install \
    --mas-catalog-version v9-260527-amd64 --mas-channel 9.1.x \
    --mas-instance-id mas1 --mas-workspace-id ws1 --mas-workspace-name 'My Workspace' \
    --superuser-username superuser --superuser-password \"\$SUPERUSER_PASSWORD\" \
    --ibm-entitlement-key \"\$IBM_ENTITLEMENT_KEY\" --license-file /mnt/home/entitlement.lic \
    --contact-email me@x.com --contact-firstname A --contact-lastname B \
    --storage-rwo ibmc-block-gold --storage-rwx ibmc-file-gold-gid \
    --storage-pipeline ibmc-file-gold-gid --storage-accessmode ReadWriteMany \
    --accept-license --no-confirm"
```

**Things that bite:**
- **App dependencies & ordering**: Monitor < 9.2 depends on IoT (IoT first); Monitor ≥ 9.2 → IoT depends on Monitor (Monitor first). Assist/Predict need Monitor. **Assist is rebranded "Collaborate"** in the MAS UI (still "Assist" in CLI/OCP).
- **Databases**: `--db2-manage` provisions an in-cluster Db2 for Manage; or **BYO** by supplying a `JdbcCfg` (+ secret) via `--additional-configs <dir>` and `--manage-jdbc workspace-application`.
- **Admin mode (MAS 9.2+)**: `cluster` (default, ClusterRoles) · `namespaced` (no ClusterRoles, prepared namespaces) · `minimal` (essential roles only; MAS UI/API can't manage app lifecycle). Non-cluster-admins must run `mas pre-install` first for `cluster`/`namespaced`. ArcGIS needs `cluster`; MVI needs an SCC exception.
- **Routing (9.2+)**: `path` (one domain, `/manage`) needs IngressController `namespaceOwnership: InterNamespaceAllowed` (`--configure-ingress` to auto-fix) vs `subdomain` (per-app domains).
- **AI Service binding**: installing AI Service with Manage (`--aiservice-channel`) auto-binds a default `user` tenant; binding to an *existing* AI Service uses `--manage-aiservice-instance-id` / `--manage-aiservice-tenant-id`.

## Update vs Upgrade (don't confuse them)

- **`mas update`** — security/bug fixes. Moves the **IBM Operator Catalog** to a newer version; OLM updates *everything in the cluster* to that tested patch level (all instances + deps; no mixing patch levels). Also aligns Mongo/Kafka/CP4D and runs automatic migrations (e.g. IBM→Red Hat Cert-Manager, Grafana v4→v5). Must pick a **newer** static catalog. Dynamic catalog = updates apply automatically.
- **`mas upgrade`** — **feature** releases. Switches a **specific instance** to a new subscription channel, within **n-1**. With a static catalog you must `update` to a catalog that contains the target version first.
```bash
mas update  -c v9-260527-amd64 --no-confirm                 # patch level, whole cluster
mas upgrade --mas-instance-id inst1 --no-confirm              # feature channel, one instance
```

## Backup & Restore

Tekton-pipeline based; runs in `mas-<instance>-pipelines` namespace, writes
`*.tar.gz` per component to a PVC, optional **S3/Artifactory** upload. **MAS
9.1.x**, **CLI ≥ v19.0.0** (backup/restore archive format is not backward
compatible). Components: catalogs, Cert-Manager (Red Hat only), MongoDB (CE only),
SLS, Suite config, **Manage** app + Db2 (other apps not yet). Restore: pipeline
restores from **S3/Artifactory** (local not yet), **same instance-id + MAS version
strongly recommended**; supports domain / SLS-URL / DRO-URL / storage-class
overrides for cross-cluster moves.
```bash
mas backup  --instance-id inst1 --backup-storage-size 50Gi --backup-manage-app --backup-manage-db --no-confirm
mas restore --instance-id inst1 --restore-version 20260117-191701 --restore-manage-app --restore-manage-db --no-confirm
```
`--skip-pre-check` only in emergencies; `--no-clean-backup` to inspect the workspace.

## Disconnected / airgap

1. **Mirror images** (`mas mirror-images`) — modes `direct`, `to-filesystem`, `from-filesystem` (two-phase recommended). Select content with `--mirror-catalog/--mirror-core/--mirror-manage/--mirror-iot/...`; everything ≈ **484 GB** (Manage ~8G, Core ~4G, Visual Inspection ~40G, WML/WSL/Spark dominate CP4D). Use `MIRROR_SINGLE_ARCH=amd64` to avoid pulling 3 arches. Also run **`mirror-redhat-images`** (DRO, Cert-Manager, Grafana) or install fails.
2. **`mas configure-airgap`** — creates the `mas-and-dependencies` `ImageDigestMirrorSet`, pull secret, trusts the registry CA; triggers a rolling node restart (30–60 min). `--setup-redhat-catalogs` sets up RH/community/certified catalogs with IDMS. **Not on ROKS** (IDMS disabled).
```bash
mas configure-airgap -H myregistry.com -P 5000 -u $REGISTRY_USERNAME -p $REGISTRY_PASSWORD \
  --ca-file /mnt/local/registry-ca.crt --no-confirm
```

## Diagnostics & teardown

```bash
mas must-gather -d /mnt/home/must-gather                      # full diagnostic archive
mas must-gather -d ... --mas-instance-ids inst1 --collectors mas --mas-app-ids core,manage   # scoped
mas debug threaddump --namespace mas-inst1-manage -s ui -t 10 -n 5 -d /mnt/home   # 5 javacores
mas debug coredump   --namespace mas-inst1-manage -s ui -g -d /mnt/home
mas uninstall --mas-instance-id inst1 --no-confirm            # add --uninstall-* / --uninstall-all-deps for shared deps (careful on shared clusters)
```
`--secret-data` includes secret values in must-gather (off by default); `--no-logs` for a fast collection.

## EAM 7 → MAS 9 migration (BYO-database pattern)

A high-value pre-sales/migration story: point a fresh Manage install at an
**existing EAM 7 database** and let the install upgrade the schema.
1. Provision OCP (`provision-roks`).
2. Stop the EAM WebSphere app servers (Manage + EAM can't share the live DB; install upgrades the schema beyond EAM support). Create a `JdbcCfg` + credentials secret pointing at the DB (`~/mas9demo/...jdbc.yaml`).
3. (Optional) `SmtpCfg` so migrated users get generated passwords by email.
4. `mas install --manage-jdbc workspace-application --additional-configs /mnt/home/mas9demo ...` — users from EAM can log in once it completes.
   - For a **fresh** DB instead (no migration), drop the JdbcCfg and add `--db2-manage`.

## Static (reproducible) versioning

For 6–12 month stability windows, pin **all four** together — OCP patch version,
Red Hat catalog **digests** (disable registry poll), IBM MAS catalog version, MAS
CLI version — and document the exact `mas install` command. Pinning only some
yields an unsupported, drifting config; older pins accrue security exposure.

---

External: CLI docs https://ibm-mas.github.io/cli/ · Ansible engine
https://ibm-mas.github.io/ansible-devops/ · catalog directory in the CLI docs
"Operator Catalogs". This reference is the platform layer; once MAS is up, return
to **connect-auth.md** (§2 preflight) to start loading/querying/scripting.
