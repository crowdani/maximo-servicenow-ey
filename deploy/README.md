# Deploying to OpenShift

```
oc login ...            # the cluster you want
./deploy/deploy.sh      # build, deploy, restart; prints the URL
```

Re-run the same command to ship a change. It rebuilds the image from `apps/` and restarts the pod.

| Piece | Detail |
|---|---|
| Namespace | `resilient-railway` (override with `NS=...`) |
| Image | built in-cluster from `deploy/Dockerfile` (UBI9 Python 3.12); holds `apps/` and only the two track geometry files |
| Secret | `rr-maximo`: base URL, API key, site, org. Created from `maximo.env` by the script; never in the image or the repo |
| Workload | 1 replica (the app caches for 5 s in memory); 256 Mi to 768 Mi |
| Route | `https://resilient-railway-resilient-railway.<cluster domain>/`, edge TLS, HTTP redirects to HTTPS |

Local runs are unchanged (`RR_PORT=8780 python3 apps/server.py` reads `maximo.env`). In the container the same settings come from environment variables, which take precedence.

## Know before sharing the URL
- The route is **open**: no login. Anyone with the URL can read Maximo data and use the persona screens, which write to Maximo.
- The persona is chosen by a browser header, not by authentication. Make and reset need the header for Daniel Crow, which anyone can set.
- The cluster app and your laptop app use the **same Maximo**, so they share events and in-baskets.
- To lock it down later, put the OpenShift OAuth proxy in front of the service and remove the public route.

## Operate
```
oc logs -f deploy/resilient-railway -n resilient-railway
oc rollout restart deploy/resilient-railway -n resilient-railway
oc delete project resilient-railway          # remove everything
```
