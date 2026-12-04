# 04 - Platform: local Kubernetes, ingress, NetworkPolicy, Jenkins, registry, GitHub Actions, branch protection

Research date: 2026-12-04. Read-only research; nothing was installed, started or changed.

How to read this file

- Every version number was read on 2026-12-04 from the project's own repo, release page, registry API or official docs. The URL follows each claim. Statements are paraphrased from the cited page, not quoted, unless shown in quotation marks.
- "ESTIMATE" means a figure I derived myself, not a published number. "UNVERIFIED" means I could not confirm it against a primary source in this session. Both are collected again at the end.
- Long docs pages were read through a fetch tool that summarises; where exact text mattered (manifests, flags, commit SHAs) I read the raw file or the API directly.
- The WSL2 Ubuntu distro was stopped during this research and was not started, so the local `kubectl`, `docker` and `minikube` versions were not re-checked. Machine facts are taken from the task description.
- Names used in snippets: namespace `idea-validator`, cluster `idea`, gateway Deployment `gateway`, internet-facing service label `app=tool-layer`. `OWNER/REPO` is a placeholder.

---

## 1. Local cluster choice

### 1.1 Current releases

| Tool | Latest | Date | Default Kubernetes | Source |
|---|---|---|---|---|
| minikube | v1.39.0 (installed: v1.37.0, two releases behind) | 2026-09-01 | v1.37.0 | https://github.com/kubernetes/minikube/releases/tag/v1.39.0 |
| kind | v0.33.0 | 26 Aug 2026 | `kindest/node:v1.37.0` | https://github.com/kubernetes-sigs/kind/releases |
| k3d | v5.9.0 | 2026-06-02 | built-in default k3s 1.32; any k3s image can be passed with `--image` | https://github.com/k3d-io/k3d/releases |
| k3s | v1.37.3+k3s1, v1.36.7+k3s1, v1.35.11+k3s1 (all 2026-12-02) | | | https://github.com/k3s-io/k3s/releases |

Image tags `rancher/k3s:v1.35.11-k3s1`, `v1.36.7-k3s1`, `v1.37.3-k3s1` exist on Docker Hub. https://hub.docker.com/v2/repositories/rancher/k3s/tags/v1.35.11-k3s1

### 1.2 Comparison

| | minikube (docker driver) | kind | k3d (k3s in Docker) |
|---|---|---|---|
| NetworkPolicy enforced? | Not by default: the default CNI does not enforce policies; start with `--cni calico` (valid `--cni` values: auto, bridge, calico, cilium, flannel, kindnet). https://minikube.sigs.k8s.io/docs/handbook/network_policy/ , https://minikube.sigs.k8s.io/docs/commands/start/ | Yes, out of the box since v0.24.0, through the kube-network-policies project; replacing the default CNI is supported only on a best-effort basis. https://github.com/kubernetes-sigs/kind/releases , https://kind.sigs.k8s.io/docs/user/configuration/ | Yes, out of the box: k3s embeds a network policy controller built on kube-router's netpol library; it is off only when started with `--disable-network-policy`. https://docs.k3s.io/networking/networking-services |
| Enforcing component | Calico v3.32.2 or Cilium v1.20.1 (versions bundled with v1.39.0). https://github.com/kubernetes/minikube/releases/tag/v1.39.0 | kube-network-policies inside the default kindnet setup | kube-router netpol controller inside the k3s process (flannel VXLAN stays the CNI). https://docs.k3s.io/networking/basic-network-options |
| Idle memory | Published: needs 2 GB of free memory. https://minikube.sigs.k8s.io/docs/start/ ESTIMATE: 0.9 to 1.2 GB for the kubeadm control plane plus 0.2 to 0.35 GB for Calico (0.3 to 0.5 GB for Cilium) | No published idle figure. ESTIMATE: 0.8 to 1.1 GB (kubeadm control plane, two CoreDNS pods, kindnet) | Published: k3s server minimum 2 cores / 2 GB; 1596 MB measured for a k3s server with all packaged components plus a Prometheus/Grafana stack and a sample app (k3s v1.26.5). https://docs.k3s.io/installation/requirements , https://docs.k3s.io/reference/resource-profiling ESTIMATE for this project: 0.65 to 0.95 GB including Traefik, CoreDNS, metrics-server |
| Images into the cluster | `minikube image load my_image` (works with containerd), `minikube image build`, or the `registry` addon (push to `$(minikube ip):5000`, needs insecure-registry setup). https://minikube.sigs.k8s.io/docs/handbook/pushing/ | `kind load docker-image img:tag`; avoid `:latest` or set `imagePullPolicy: IfNotPresent`. https://kind.sigs.k8s.io/docs/user/quick-start/ | `k3d image import img:tag -c idea`, or a k3d-managed registry (`k3d registry create`, `--registry-use`). https://k3d.io/stable/usage/commands/k3d_image_import/ , https://k3d.io/stable/usage/registries/ |
| Ingress | `ingress` addon = ingress-nginx (retired, see section 2). A `traefik` addon exists only from v1.39.0 and is labelled third-party, not maintained by the minikube maintainers. https://minikube.sigs.k8s.io/docs/handbook/addons/traefik/ | Needs the separate cloud-provider-kind process (v0.12.0), which handles Ingress itself since v0.9.0. https://kind.sigs.k8s.io/docs/user/ingress/ , https://github.com/kubernetes-sigs/cloud-provider-kind/releases | Traefik v3 is a packaged component, exposed on ports 80/443 through ServiceLB; k3d maps a host port to it with `-p "8081:80@loadbalancer"`. https://docs.k3s.io/networking/networking-services , https://k3d.io/stable/usage/exposing_services/ |
| metrics-server | Addon: `minikube addons enable metrics-server` (v0.9.0 in v1.39.0). https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale-walkthrough/ , https://github.com/kubernetes/minikube/releases/tag/v1.39.0 | Not bundled; install the upstream manifest and add `--kubelet-insecure-tls` (UNVERIFIED for kind specifically; the flag is documented at https://github.com/kubernetes-sigs/metrics-server) | Packaged component, deployed by default (v0.9.1). https://docs.k3s.io/installation/packaged-components |
| Default StorageClass for PVCs | storage-provisioner addon (UNVERIFIED today) | local-path (UNVERIFIED today) | `local-path`, marked default, `WaitForFirstConsumer`. https://raw.githubusercontent.com/k3s-io/k3s/master/manifests/local-storage.yaml |
| Reach from the Windows browser | Node IP is on a Docker network inside WSL; needs `--ports`, a tunnel or a port-forward | Needs port mappings or cloud-provider-kind | Host port mapping; WSL2 forwards `localhost` ports to Windows by default (`localhostForwarding` defaults to true). https://learn.microsoft.com/en-us/windows/wsl/wsl-config |

### 1.3 Recommendation: k3d v5.9.0 with k3s v1.35.11+k3s1

Reasons, all from the table: NetworkPolicy, ingress, metrics-server, a default StorageClass and a registry workflow are present without extra installs; it has the smallest control plane; and it removes the dependency on the retired ingress-nginx. The cost is one new binary inside WSL. Staying on minikube would also mean installing something, because only v1.39.0 offers a non-retired ingress addon.

Why k3s 1.35 and not 1.37: k3d v5.9.0 was released before Kubernetes 1.37, and its own docs use a `v1.35.x-k3s1` image in the config example. https://raw.githubusercontent.com/k3d-io/k3d/main/docs/usage/configfile.md kubectl has to be within one minor version of the cluster, so kubectl 1.34 to 1.36 works with it; check `kubectl version --client` first. https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/

Components inside k3s v1.35.11+k3s1: Kubernetes v1.35.11, Traefik v3.7.19, metrics-server v0.9.1, CoreDNS v1.15.0, flannel v0.28.11, containerd v2.2.10-k3s1, local-path-provisioner v0.0.37. https://github.com/k3s-io/k3s/releases/tag/v1.35.11%2Bk3s1

Install (documented form, pinned): `curl -s https://raw.githubusercontent.com/k3d-io/k3d/main/install.sh | TAG=v5.9.0 bash`. Requires Docker 20.10.5 or newer. Read the script before piping it to bash, or download the release binary instead. https://raw.githubusercontent.com/k3d-io/k3d/main/docs/index.md

Cluster definition (keep in the repo as `k8s/k3d/cluster.yaml`; field names from the k3d config reference https://raw.githubusercontent.com/k3d-io/k3d/main/docs/usage/configfile.md):

```yaml
apiVersion: k3d.io/v1alpha5
kind: Simple
metadata:
  name: idea                       # node container: k3d-idea-server-0, load balancer: k3d-idea-serverlb
servers: 1
agents: 0
image: rancher/k3s:v1.35.11-k3s1
kubeAPI:
  hostIP: "127.0.0.1"
  hostPort: "6550"
ports:
  - port: 8081:80                  # http://localhost:8081 -> Traefik "web" entry point
    nodeFilters:
      - loadbalancer
registries:
  use:
    - k3d-registry.localhost:5000  # created beforehand, see below
options:
  k3d:
    wait: true
    timeout: "180s"
  kubeconfig:
    updateDefaultKubeconfig: true
    switchCurrentContext: true
```

Exact start commands:

```bash
k3d registry create registry.localhost --port 5000      # container name becomes k3d-registry.localhost
k3d cluster create --config k8s/k3d/cluster.yaml
kubectl get nodes
kubectl top nodes                                        # works once metrics-server has scraped (about a minute)
kubectl create namespace idea-validator
```

Equivalent single command without the file:

```bash
k3d cluster create idea --image rancher/k3s:v1.35.11-k3s1 --servers 1 --agents 0 \
  --api-port 127.0.0.1:6550 -p "8081:80@loadbalancer" \
  --registry-use k3d-registry.localhost:5000 --wait --timeout 180s
```

Flags: https://k3d.io/stable/usage/commands/k3d_cluster_create/ . Registry naming and `--registry-use`: https://k3d.io/stable/usage/registries/

Optional: `--servers-memory 8g` puts a Docker memory limit on the node container. https://k3d.io/stable/usage/commands/k3d_cluster_create/

Fallback if the team must stay on minikube: upgrade to v1.39.0, then
`minikube start --driver=docker --container-runtime=containerd --cni=calico --cpus=6 --memory=7g --addons=metrics-server` and `minikube addons enable traefik` (the `ingress` and `traefik` addons cannot both be enabled). https://minikube.sigs.k8s.io/docs/commands/start/ , https://minikube.sigs.k8s.io/docs/handbook/addons/traefik/

---

## 2. Ingress after the ingress-nginx retirement

Status today

- The retirement was announced on 11 Nov 2025: best-effort maintenance until March 2026, and after that no releases, bug fixes or security fixes. Existing deployments keep working and the published charts and images stay available. https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/
- The repository was archived on 24 Mar 2026 and is read-only. The last release is controller v1.15.1. https://github.com/kubernetes/ingress-nginx
- Recommended replacement in the same post: move to Gateway API, or to one of the other Ingress controllers listed in the Kubernetes docs if Ingress must be kept. InGate, the intended successor, is retired as well. https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/
- The Ingress API itself stays: it is frozen (no new features) but generally available, and the project states it has no plans to remove it. https://kubernetes.io/docs/concepts/services-networking/ingress/

What minikube installs now

- `minikube addons enable ingress` still installs ingress-nginx; v1.39.0 bumped it to v1.15.1, the final release. https://github.com/kubernetes/minikube/releases/tag/v1.39.0
- minikube's docs now call the `ingress` (nginx) addon unmaintained and recommend the `traefik` addon. That addon needs minikube v1.39.0 or higher, installs the official Helm chart into `kube-system`, binds node ports 80/443 via hostPort and registers IngressClass `traefik` as the default. https://minikube.sigs.k8s.io/docs/handbook/addons/traefik/
- The ingress-nginx version shipped by the installed minikube v1.37.0 is UNVERIFIED (v1.38.1 moved it from v1.14.2 to v1.14.3, so it is older than that). https://github.com/kubernetes/minikube/releases

Recommendation: Traefik v3 as bundled with k3s, driven by a plain `Ingress` resource

- It satisfies "a single Ingress entry point" literally (an `Ingress` object), needs no install on k3d, and Traefik also offers optional Gateway API support if the team wants to mention the migration path. https://docs.k3s.io/networking/networking-services
- Gateway API with a separate implementation is the strategic direction, but it adds CRDs, a controller choice and new resource kinds for no marks here.

SSE behaviour of Traefik

- Responses recognised as streaming are flushed immediately; the 100 ms flush interval does not apply to them. https://doc.traefik.io/traefik/reference/routing-configuration/http/load-balancing/service/
- Entry-point timeouts (docs for v3.8): `readTimeout` default 60 s (time allowed to read the whole request including its body), `writeTimeout` default 0 s (no limit), `idleTimeout` default 180 s. https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/
- Risk: the 60 s `readTimeout` has cut long-lived streams at exactly 60 seconds. In traefik/traefik issue 10652 a bidirectional gRPC stream was closed after 60 s although both sides sent data every 30 s; the maintainer named the default `readTimeout` as the cause and setting it to 0 fixed it. Whether a browser SSE stream over HTTP/1.1 is cut the same way is UNVERIFIED, so set the value explicitly and test. https://github.com/traefik/traefik/issues/10652
- Per-router `respondingTimeouts` exist only from Traefik v3.8; k3s v1.35.11 ships v3.7.19, so the entry point is the place to set it. https://doc.traefik.io/traefik/v3.8/migrate/v3/
- k3d's own load balancer in front of the node is an nginx TCP proxy with `proxy_timeout` 600 (seconds), so a stream with no bytes for 10 minutes is dropped. FastAPI's 15-second SSE keep-alive comments (see 03, section 6.1) cover this. https://raw.githubusercontent.com/k3d-io/k3d/main/proxy/templates/nginx.tmpl

Traefik on k3s is customised with a `HelmChartConfig` named `traefik` in `kube-system`; the packaged manifest must not be edited. https://docs.k3s.io/add-ons/helm The chart key is `ports.<entrypoint>.transport.respondingTimeouts.readTimeout`. https://raw.githubusercontent.com/traefik/traefik-helm-chart/master/traefik/values.yaml

```yaml
# k8s/k3d/traefik-config.yaml  (kubectl apply -f; cluster-level, not part of the app namespace)
apiVersion: helm.cattle.io/v1
kind: HelmChartConfig
metadata:
  name: traefik
  namespace: kube-system
spec:
  valuesContent: |-
    ports:
      web:
        transport:
          respondingTimeouts:
            readTimeout: "0s"      # no cut-off for long-lived SSE; fine on a laptop, not for a public server
```

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: idea-validator
  namespace: idea-validator
spec:
  ingressClassName: traefik          # confirm with: kubectl get ingressclass
  rules:
    - http:
        paths:
          - path: /api
            pathType: Prefix
            backend:
              service: { name: gateway, port: { number: 8000 } }
          - path: /
            pathType: Prefix
            backend:
              service: { name: ui, port: { number: 80 } }
```

Test: `curl -N http://localhost:8081/api/runs/<id>/events` and leave it open for more than two minutes; the stream must survive the 60 s mark.

---

## 3. NetworkPolicy

### 3.1 Facts the manifests rely on

- A NetworkPolicy has no effect unless the cluster's network plugin implements it. https://kubernetes.io/docs/concepts/services-networking/network-policies/
- Policies are additive: what a pod may do in one direction is the union of all policies that select it. Reply traffic of an allowed connection is allowed implicitly. https://kubernetes.io/docs/concepts/services-networking/network-policies/
- Every namespace carries the immutable label `kubernetes.io/metadata.name`. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/concepts/services-networking/network-policies.md
- `namespaceSelector` and `podSelector` in ONE list element mean AND; as two list elements (two dashes) they mean OR, which is far wider. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/concepts/services-networking/network-policies.md
- On k3s, CoreDNS pods are labelled `k8s-app: kube-dns`, live in `kube-system` and listen on 53/UDP and 53/TCP. https://raw.githubusercontent.com/k3s-io/k3s/master/manifests/coredns.yaml
- k3s defaults: pod CIDR 10.42.0.0/16, service CIDR 10.43.0.0/16, cluster DNS 10.43.0.10. All inside 10.0.0.0/8. https://docs.k3s.io/cli/server
- Traffic between a pod and its own node is always allowed, so kubelet liveness and readiness probes keep working. https://kubernetes.io/docs/concepts/services-networking/network-policies/

### 3.2 Manifests (`k8s/base/networkpolicy.yaml`)

```yaml
# 1. Default deny egress for every pod in the namespace
#    (same shape as the upstream example:
#    https://raw.githubusercontent.com/kubernetes/website/main/content/en/examples/service/networking/network-policy-default-deny-egress.yaml)
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-egress
  namespace: idea-validator
spec:
  podSelector: {}
  policyTypes:
    - Egress
---
# 2. Allow DNS to CoreDNS only
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-dns
  namespace: idea-validator
spec:
  podSelector: {}
  policyTypes:
    - Egress
  egress:
    - to:
        - namespaceSelector:
            matchLabels:
              kubernetes.io/metadata.name: kube-system
          podSelector:                 # same list element as namespaceSelector = AND
            matchLabels:
              k8s-app: kube-dns
      ports:
        - protocol: UDP
          port: 53
        - protocol: TCP
          port: 53
---
# 3. Allow traffic between the project's own pods
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-same-namespace
  namespace: idea-validator
spec:
  podSelector: {}
  policyTypes:
    - Egress
  egress:
    - to:
        - podSelector: {}              # all pods in this namespace
---
# 4. Internet egress for the tool layer only
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-internet-tool-layer
  namespace: idea-validator
spec:
  podSelector:
    matchLabels:
      app: tool-layer
  policyTypes:
    - Egress
  egress:
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
            except:
              - 10.0.0.0/8             # k3s pods 10.42/16, services 10.43/16
              - 172.16.0.0/12          # Docker and WSL NAT networks
              - 192.168.0.0/16         # home LAN
              - 169.254.0.0/16         # link-local
              - 100.64.0.0/10          # carrier-grade NAT range
      ports:
        - protocol: TCP
          port: 443
        - protocol: TCP
          port: 80
```

### 3.3 Demonstration

The service images are slim Python images without curl, so use Python itself. DNS is allowed for everyone, so the blocked pod resolves the name and then times out on connect; that timeout is the expected "blocked" result.

```bash
kubectl -n idea-validator get networkpolicy

# A. From a pod that is NOT the tool layer: must fail (timeout after 5 s, non-zero exit)
kubectl -n idea-validator exec deploy/gateway -- \
  python -c "import urllib.request as u; print(u.urlopen('https://example.com', timeout=5).status)"

# B. From the tool-layer pod: must print 200
kubectl -n idea-validator exec deploy/tool-layer -- \
  python -c "import urllib.request as u; print(u.urlopen('https://example.com', timeout=5).status)"

# C. Internal traffic still works from the blocked pod (adjust port and path)
kubectl -n idea-validator exec deploy/gateway -- \
  python -c "import urllib.request as u; print(u.urlopen('http://tool-layer:8000/health', timeout=5).status)"
```

For the screenshot, run A and B before applying the policies (both succeed) and again after (only B succeeds). Use new connections each time.

### 3.4 Gotchas

- Ingress controller: Traefik runs in `kube-system` and sends traffic INTO the namespace. The policies above restrict egress only, and replies are allowed implicitly, so the ingress path needs no extra rule. If a default-deny INGRESS policy is added later, Traefik and metrics-server are blocked until allowed; the k3s hardening guide selects them with `app.kubernetes.io/name: traefik`, `svccontroller.k3s.cattle.io/svcname: traefik` (ServiceLB pods) and `k8s-app: metrics-server`. https://docs.k3s.io/security/hardening-guide
- Metrics scraping: a Prometheus pod inside `idea-validator` scraping pods in the same namespace is covered by policy 3. It cannot reach targets in other namespaces (Traefik's metrics port in `kube-system`, kube-state-metrics elsewhere) or the Kubernetes API for `kubernetes_sd_configs` without an extra egress rule for the Prometheus pod. Simplest: static or DNS-based scrape targets inside the namespace. `kubectl top` and the HPA are unaffected, because metrics-server lives in `kube-system` and scrapes kubelets.
- API server access: any pod that calls the Kubernetes API needs its own egress rule. The docs say it is undefined whether address rewriting happens before or after policy evaluation for `ipBlock`, so a rule for the service IP 10.43.0.1 may also need the node address and port 6443. Avoid the need if possible. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/concepts/services-networking/network-policies.md
- CronJobs and the evaluation Job run in the same namespace and are therefore also denied internet. Data collection must call the tool-layer service (consistent with reading A2 in 00-requirements), not the internet directly.
- An initContainer that downloads the GGUF model from the internet will hang under these policies. Bake the model into the image or load it into the PVC another way. Image pulls are done by the node, not by the pod, and are not affected.
- The policy is label-based: any pod created with `app=tool-layer` gets internet access. Say so in the report.
- NetworkPolicy cannot log blocked traffic and has no explicit deny rule. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/concepts/services-networking/network-policies.md
- If the k3s network policy controller is ever disabled, its iptables rules stay until cleaned manually. https://docs.k3s.io/networking/networking-services

---

## 4. Autoscaling and measurements

- metrics-server is deployed by default on k3s (v0.9.1, `--metric-resolution=15s`, requests 100m CPU / 70Mi). `kubectl top nodes` and `kubectl top pods -n idea-validator --containers` work without setup. https://docs.k3s.io/installation/packaged-components , https://raw.githubusercontent.com/k3s-io/k3s/master/manifests/metrics-server/metrics-server-deployment.yaml
- The stable HPA API is `autoscaling/v2`. The controller syncs every 15 seconds by default. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale.md
- Utilisation is a percentage of the container's CPU REQUEST. If any container in the pod has no CPU request, the HPA does nothing for that metric, so every container in the gateway pod needs one. https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/
- Defaults: scale-up has no stabilisation window; scale-down waits 300 seconds; changes within 10 percent of the target are ignored. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale.md

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: gateway
  namespace: idea-validator
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: gateway
  minReplicas: 1
  maxReplicas: 3
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 60
  behavior:
    scaleUp:
      stabilizationWindowSeconds: 0
    scaleDown:
      stabilizationWindowSeconds: 60     # default is 300; shorter so the demo shows scale-in
```

Remove `spec.replicas` from the gateway Deployment manifest once the HPA owns it, otherwise each `kubectl apply` resets the count (own recommendation; not re-read in the docs today).

Load generation, adapted from the official walkthrough (a `busybox:1.28` pod running `wget` in a loop with a 0.01 s sleep). https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/tasks/run-application/horizontal-pod-autoscale-walkthrough.md

```bash
# terminal 1
kubectl -n idea-validator get hpa gateway --watch

# terminals 2..4 (several in parallel; names must differ)
kubectl -n idea-validator run load-1 --rm -i --tty --image=busybox:1.28 --restart=Never -- \
  /bin/sh -c "while sleep 0.01; do wget -q -O- http://gateway:8000/health; done"
```

- The load pods sit inside the namespace, so policies 2 and 3 let them reach the gateway.
- A FastAPI health endpoint is cheap. Scaling triggers on usage relative to the request, so with a request of about 100m and a 60 percent target, roughly 60m of sustained CPU is enough. If `kubectl top` shows the gateway far below that under load, add more load pods or set the request to what was actually measured. ESTIMATE.
- The walkthrough warns that scaling can take a few minutes to show. https://raw.githubusercontent.com/kubernetes/website/main/content/en/docs/tasks/run-application/horizontal-pod-autoscale-walkthrough.md

---

## 5. Memory budget

Published figures

| Component | Published figure | Source |
|---|---|---|
| WSL2 VM | default memory is 50% of Windows RAM (8 GB here), swap 25% | https://learn.microsoft.com/en-us/windows/wsl/wsl-config |
| k3s server | minimum 2 cores / 2 GB; 1596 MB measured for server + all packaged components + Prometheus/Grafana stack + sample app (v1.26.5) | https://docs.k3s.io/installation/requirements , https://docs.k3s.io/reference/resource-profiling |
| CoreDNS (k3s) | request 70Mi, limit 170Mi | https://raw.githubusercontent.com/k3s-io/k3s/master/manifests/coredns.yaml |
| metrics-server | k3s manifest requests 70Mi; upstream default 200MiB for up to 100 nodes | https://raw.githubusercontent.com/k3s-io/k3s/master/manifests/metrics-server/metrics-server-deployment.yaml , https://github.com/kubernetes-sigs/metrics-server |
| PostgreSQL | `shared_buffers` default 128MB, `work_mem` 4MB | https://www.postgresql.org/docs/current/runtime-config-resource.html |
| Redis | an empty instance uses about 3 MB | https://redis.io/docs/latest/develop/get-started/faq/ |
| Qdrant | dense vectors = points x dimensions x 4 bytes, plus about 20% headroom | https://qdrant.tech/documentation/capacity-planning/ |
| Grafana | minimum recommended memory 512 MB | https://grafana.com/docs/grafana/latest/setup-grafana/installation/ |
| Jenkins | minimum 256 MB; 4 GB or more recommended for a small team | https://www.jenkins.io/doc/book/installing/linux/ |
| llama.cpp server | no published figure. The model is memory-mapped by default (`--load-mode auto`); the prompt cache `--cache-ram` defaults to 8192 MiB | https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md |

Idle budget for this project (all ESTIMATES unless a row above applies; measure with `kubectl top` and `docker stats` and replace)

| Item | Low | High | Note |
|---|---|---|---|
| k3s server process (API server, controllers, scheduler, kubelet, containerd, SQLite, flannel, network policy controller) | 0.50 GB | 0.70 GB | |
| Packaged add-ons: Traefik, CoreDNS, metrics-server, local-path, ServiceLB | 0.15 GB | 0.25 GB | network plugin and ingress are inside these two rows |
| k3d load balancer + registry containers | 0.03 GB | 0.06 GB | |
| PostgreSQL | 0.06 GB | 0.15 GB | default `shared_buffers` |
| Redis | 0.01 GB | 0.03 GB | |
| Qdrant | 0.15 GB | 0.40 GB | same estimate as 03, section 1.1 |
| Prometheus | 0.20 GB | 0.40 GB | same estimate as 03, section 7.2 |
| Grafana | 0.15 GB | 0.30 GB | same estimate as 03, section 7.2 |
| llama.cpp with a 1.1 to 2.0 GB GGUF | 1.30 GB | 2.50 GB | file size plus 0.2 to 0.5 GB for context; assumes `--cache-ram 0` |
| 13 FastAPI/uvicorn services, one worker each | 0.80 GB | 1.30 GB | 60 to 100 MB each |
| Extra for the service that loads the ONNX embedder and reranker | 0.30 GB | 0.60 GB | see 03, section 2 |
| React UI (static files behind nginx) | 0.01 GB | 0.02 GB | |
| Jenkins container, heap capped at 512 to 768 MB | 0.70 GB | 1.20 GB | outside the cluster |
| Docker daemon, containerd, Ubuntu userland in WSL | 0.30 GB | 0.50 GB | |
| Total idle | 4.7 GB | 8.4 GB | midpoint about 6.5 GB |

Cross-check: rows 1 and 2 plus Prometheus and Grafana add up to 1.0 to 1.65 GB, in line with the 1596 MB that k3s published for that combination.

Peaks on top of idle (ESTIMATES): image builds in the host Docker daemon 0.5 to 1.5 GB; a rolling update with `maxUnavailable: 0` runs one extra pod per Deployment being updated (for the model server that is another 1.3 to 2.5 GB for a short time); HPA at three gateway replicas about 0.2 GB; the evaluation Job 0.2 to 0.5 GB.

Verdict

- 8 GB: idle fits only at the low to middle end and leaves no room for a build plus a rollout. Expect swapping or OOM kills during Jenkins runs.
- 10 GB: fits, with roughly 1.5 to 3 GB of headroom at the midpoint. This is the setting to use. It leaves about 6 GB for Windows, so close heavy desktop apps during demos.
- `.wslconfig` keys (documented; `wsl --shutdown` is needed for changes to apply): `[wsl2]` `memory=10GB`, `processors=6`, `swap=4GB`. https://learn.microsoft.com/en-us/windows/wsl/wsl-config

What to cut first, in order

1. Stop the Jenkins container whenever CD is not being demonstrated (0.7 to 1.2 GB), and keep its heap capped (`JENKINS_JAVA_OPTS=-Xmx768m`). https://github.com/jenkinsci/docker/blob/master/README.md
2. Use the 1.1 GB Q4_K_M 1.5B model instead of a 2 GB 3B model (about 0.9 GB), and run llama.cpp with `--cache-ram 0`, a small `-c` and `--parallel 1`.
3. Give the model server `strategy: Recreate` (or do not roll it during the demo) so two copies never coexist; keep `RollingUpdate` with `maxUnavailable: 0` on the stateless services.
4. Never run an image build and the nightly evaluation at the same time (`disableConcurrentBuilds()` in the Jenkinsfile).
5. One uvicorn worker per service, no reload mode; only one service loads the ONNX models.
6. Shorten Prometheus retention and set memory limits of 512Mi on Prometheus and Grafana.

---

## 6. Jenkins

### 6.1 Image

- Current LTS: 2.580.3, released 2026-11-25 (previous: 2.580.2 on 2026-10-28). Java 21 or 25 is required; Java 17 is no longer supported. https://www.jenkins.io/changelog-stable/
- Tags that exist: `jenkins/jenkins:2.580.3-lts-jdk21` (pin this), `2.580.3-jdk21`, `2.580.3-lts`, `2.580.3-lts-slim`, `2.580.3-lts-alpine`, `2.580.3-lts-jdk25`. The floating tag is `lts-jdk21`. https://hub.docker.com/v2/repositories/jenkins/jenkins/tags?name=2.580.3&page_size=100
- The official image has no Docker CLI; the Jenkins docs give the Dockerfile that adds `docker-ce-cli` from Docker's Debian repository. https://www.jenkins.io/doc/book/installing/docker/
- Plugins are preinstalled from a file with `jenkins-plugin-cli -f /usr/share/jenkins/ref/plugins.txt`; pinned versions are produced with `jenkins-plugin-cli -f ... --available-updates --output txt`. https://github.com/jenkinsci/docker/blob/master/README.md
- kubectl download URL pattern and checksum check; the latest 1.35 patch is v1.35.11. https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/ , https://dl.k8s.io/release/stable-1.35.txt
- `docker-buildx-plugin` is the package name of the BuildKit client plugin in Docker's apt repository. https://docs.docker.com/engine/install/debian/

```dockerfile
# jenkins/Dockerfile
FROM jenkins/jenkins:2.580.3-lts-jdk21
USER root
# Docker CLI only (no daemon), following the Jenkins install guide
RUN apt-get update && apt-get install -y lsb-release ca-certificates curl && \
    install -m 0755 -d /etc/apt/keyrings && \
    curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc && \
    chmod a+r /etc/apt/keyrings/docker.asc && \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
    https://download.docker.com/linux/debian $(. /etc/os-release && echo \"$VERSION_CODENAME\") stable" \
    | tee /etc/apt/sources.list.d/docker.list > /dev/null && \
    apt-get update && apt-get install -y docker-ce-cli docker-buildx-plugin && \
    apt-get clean && rm -rf /var/lib/apt/lists/*
# kubectl, pinned to the cluster's minor version, checksum verified
ARG KUBECTL_VERSION=v1.35.11
RUN curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" && \
    curl -fsSLo /tmp/kubectl.sha256 "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl.sha256" && \
    echo "$(cat /tmp/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum --check && \
    chmod 0755 /usr/local/bin/kubectl && rm /tmp/kubectl.sha256
USER jenkins
COPY --chown=jenkins:jenkins plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli -f /usr/share/jenkins/ref/plugins.txt
COPY --chown=jenkins:jenkins casc/jenkins.yaml /usr/share/jenkins/ref/casc/jenkins.yaml
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/ref/casc/jenkins.yaml
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false"
```

`plugins.txt` (pinned on 2026-12-05: the eight names below plus everything they pull in): `workflow-aggregator`, `git`, `configuration-as-code`, `job-dsl`, `credentials-binding`, `plain-credentials`, `timestamper`, `pipeline-stage-view`. Exact current plugin versions are UNVERIFIED.

`jenkins.install.runSetupWizard=false` skips the wizard and leaves Jenkins open unless a security realm is configured, which the JCasC file below does. It only takes effect on the first start of a given Jenkins home. https://www.jenkins.io/doc/book/managing/system-properties/

### 6.2 Access to Docker and to the cluster

Docker daemon: mount the host socket and add the socket's group. The CLI in the container then drives the WSL Docker daemon, so builds and pushes happen on the host side. This is root-equivalent access to the WSL VM; acceptable for a local demo, and lighter than the docker-in-docker setup in the Jenkins guide. https://docs.docker.com/reference/cli/docker/container/run/

Cluster API, option A (network attachment): containers on the same user-defined network resolve each other by name. https://docs.docker.com/reference/cli/docker/container/run/ k3d passes the load balancer's name to k3s as `--tls-san`, so the API certificate is valid for `k3d-idea-serverlb`. https://raw.githubusercontent.com/k3d-io/k3d/main/pkg/client/node.go , https://raw.githubusercontent.com/k3d-io/k3d/main/pkg/client/cluster.go

```bash
# kubeconfig for Jenkins: same credentials, in-network server address
k3d kubeconfig get idea > "$HOME/jenkins-secrets/kubeconfig"
sed -E -i 's#server: https://[^ ]+#server: https://k3d-idea-serverlb:6443#' "$HOME/jenkins-secrets/kubeconfig"

docker build -t idea-jenkins:2.580.3-1 jenkins/
docker run -d --name jenkins --restart=on-failure \
  --network k3d-idea \
  -p 8080:8080 \
  -v jenkins_home:/var/jenkins_home \
  -v /var/run/docker.sock:/var/run/docker.sock \
  --group-add "$(stat -c '%g' /var/run/docker.sock)" \
  -v "$HOME/jenkins-secrets:/run/secrets:ro" \
  -e JENKINS_ADMIN_PASSWORD \
  -e JENKINS_JAVA_OPTS="-Xmx768m" \
  idea-jenkins:2.580.3-1

docker exec jenkins kubectl --kubeconfig /run/secrets/kubeconfig get nodes   # must list the node
```

- `k3d kubeconfig get`: https://k3d.io/stable/usage/kubeconfig/
- The network name `k3d-idea` and port 6443 on the load balancer are UNVERIFIED in the docs; check with `docker network ls` and the `docker exec` test above.
- The kubeconfig holds cluster-admin credentials. Keep `jenkins-secrets/` out of git.
- From this container the ingress is `http://k3d-idea-serverlb:80`. Pushes go through the host daemon, so push to `localhost:5000`.

Option B (fallback, nothing to rewrite): run Jenkins with `--network host` instead of `--network k3d-idea -p 8080:8080`. The unmodified kubeconfig (port 6550 on loopback), `localhost:5000` and `http://localhost:8081` then work exactly as they do in the WSL shell.

### 6.3 Configuration as Code

- The plugin reads the file or folder named by `CASC_JENKINS_CONFIG` (default `$JENKINS_HOME/jenkins.yaml`). It does not install plugins. Latest release 2153.v419360f1db_66 (2026-12-01). https://github.com/jenkinsci/configuration-as-code-plugin
- Secrets: `${VAR}` from the environment, files under `/run/secrets/`, helpers `${readFile:...}` and `${readFileBase64:...}`. https://github.com/jenkinsci/configuration-as-code-plugin/blob/master/docs/features/secrets.adoc
- A secret-file credential takes base64 content in `secretBytes`, for example through `readFileBase64`. https://raw.githubusercontent.com/jenkinsci/configuration-as-code-plugin/master/demos/credentials/README.md
- Local user database: https://raw.githubusercontent.com/jenkinsci/configuration-as-code-plugin/master/demos/embedded-userdatabase/README.md
- Jobs are declared under `jobs:` as Job DSL scripts; this needs the `job-dsl` plugin. https://raw.githubusercontent.com/jenkinsci/configuration-as-code-plugin/master/demos/jobs/README.md

```yaml
# jenkins/casc/jenkins.yaml
jenkins:
  systemMessage: "Configured by JCasC. Do not edit in the UI."
  numExecutors: 1
  securityRealm:
    local:
      allowsSignup: false
      users:
        - id: "admin"
          password: "${JENKINS_ADMIN_PASSWORD}"
  authorizationStrategy:
    loggedInUsersCanDoAnything:
      allowAnonymousRead: false
credentials:
  system:
    domainCredentials:
      - credentials:
          - file:
              scope: GLOBAL
              id: "kubeconfig"
              fileName: "kubeconfig"
              secretBytes: "${readFileBase64:/run/secrets/kubeconfig}"
jobs:
  - script: >
      pipelineJob('idea-validator') {
        definition {
          cpsScm {
            scm {
              git {
                remote { url('https://github.com/OWNER/REPO.git') }
                branch('*/main')
              }
            }
            scriptPath('Jenkinsfile')
          }
        }
      }
```

The `cpsScm` block is standard Job DSL, but its exact syntax is UNVERIFIED against the Job DSL API reference today (the plugin docs confirm only `pipelineJob(String name, Closure closure)`). https://raw.githubusercontent.com/jenkinsci/job-dsl-plugin/master/docs/Job-DSL-Commands.md A public repository needs no credential for polling.

### 6.4 Pipeline syntax

- `triggers { cron('H */4 * * 1-5') }` and `triggers { pollSCM('H */4 * * 1-5') }` are the documented forms; the docs recommend the `H` (hash) symbol to spread load. https://www.jenkins.io/doc/book/pipeline/syntax/
- `when { triggeredBy 'TimerTrigger' }` and `when { triggeredBy 'SCMTrigger' }` are documented conditions. https://www.jenkins.io/doc/book/pipeline/syntax/
- The `error` step signals an error and aborts that part of the run. https://www.jenkins.io/doc/pipeline/steps/workflow-basic-steps/
- `withCredentials([file(credentialsId: ..., variable: ...)])` copies the credential file to a temporary path and puts that path in the variable. https://www.jenkins.io/doc/pipeline/steps/credentials-binding/

```groovy
pipeline {
  agent any
  options {
    disableConcurrentBuilds()
    timeout(time: 90, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '20'))
  }
  triggers {
    pollSCM('H/5 * * * *')      // a GitHub webhook cannot reach the laptop
    cron('H 2 * * *')           // nightly, in the controller's time zone
  }
  parameters {
    booleanParam(name: 'FORCE_FAIL',  defaultValue: false, description: 'Fail the smoke stage on purpose (demo)')
    booleanParam(name: 'RUN_NIGHTLY', defaultValue: false, description: 'Run the nightly evaluation stage now')
  }
  environment {
    PUSH_REGISTRY = 'localhost:5000'                 // as seen by the Docker daemon
    NS            = 'idea-validator'
  }
  stages {
    stage('Checkout') {
      steps { checkout scm }
    }
    stage('Build and push') {
      steps {
        sh '''
          for dir in services/*/; do
            svc=$(basename "$dir")
            docker build -t "$PUSH_REGISTRY/$svc:$GIT_COMMIT" "$dir"
            docker push "$PUSH_REGISTRY/$svc:$GIT_COMMIT"
          done
        '''
      }
    }
    stage('Deploy') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          // manifests reference k3d-registry.localhost:5000/<service>:IMAGE_TAG
          sh '''
            kubectl kustomize k8s/overlays/local | sed "s/:IMAGE_TAG/:$GIT_COMMIT/g" | kubectl apply -f -
            kubectl -n "$NS" rollout status deployment/gateway --timeout=180s
          '''
        }
      }
    }
    stage('Smoke test') {
      steps {
        sh 'curl -fsS http://k3d-idea-serverlb/api/health'   // option B: http://localhost:8081/api/health
        script { if (params.FORCE_FAIL) { error('Deliberate failure for the demo') } }
      }
    }
    stage('Nightly evaluation') {
      when { anyOf { triggeredBy 'TimerTrigger'; expression { params.RUN_NIGHTLY } } }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh '''
            kubectl -n "$NS" delete job evaluation --ignore-not-found
            kubectl -n "$NS" apply -f k8s/jobs/evaluation.yaml
            kubectl -n "$NS" wait --for=condition=complete job/evaluation --timeout=45m
            kubectl -n "$NS" logs job/evaluation > evaluation.json
            python3 scripts/compare_baseline.py evaluation.json eval/baseline.json
          '''
        }
      }
    }
  }
  post {
    failure {
      withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
        sh 'kubectl -n "$NS" rollout undo deployment/gateway || true'
      }
    }
  }
}
```

Notes

- Triggers declared in a Jenkinsfile are registered only after the job has run once, so start the first build by hand. UNVERIFIED in the official docs today; widely observed behaviour.
- `GIT_COMMIT` is the full SHA set by the Git plugin after checkout (not re-read today). The `python3` in the last stage must exist in the Jenkins image, or run the comparison inside the Job and let its exit code decide.
- Deliberately failing run: "Build with Parameters" and tick `FORCE_FAIL`. It fails after the deploy, so the same run also shows the `rollout undo` in `post { failure }`. An alternative that needs no parameter is a commit that breaks the smoke endpoint.
- The `rollout undo` for the report can also be shown by hand: `kubectl -n idea-validator rollout history deployment/gateway`, then `rollout undo`, then `rollout status`.

---

## 7. Registry

Facts

- Outside GitHub Actions, GHCR accepts only a personal access token (classic); fine-grained tokens are not supported. Scopes: `write:packages` to push (covers read), `read:packages` to pull, `delete:packages` to delete. Login: `echo $CR_PAT | docker login ghcr.io -u USERNAME --password-stdin`. https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry
- A package is private when first published. Public images can be pulled anonymously. Image names are `ghcr.io/NAMESPACE/IMAGE_NAME:TAG`. The label `org.opencontainers.image.source` links a package to its repository. https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry
- Cost: Packages is free for public packages, and container image storage and bandwidth on the Container registry are currently free. https://docs.github.com/en/billing/concepts/product-billing/github-packages
- A private package needs an imagePullSecret: `kubectl create secret docker-registry regcred --docker-server=ghcr.io --docker-username=... --docker-password=<PAT with read:packages>` and `imagePullSecrets: [{name: regcred}]` in each pod spec. https://kubernetes.io/docs/tasks/configure-pod-container/pull-image-private-registry/
- k3d registry: `k3d registry create registry.localhost --port 5000` creates `k3d-registry.localhost`; clusters started with `--registry-use k3d-registry.localhost:5000` can pull `k3d-registry.localhost:5000/name:tag`; from the host, `localhost:5000` also works for `docker tag` and `docker push` (but not in manifests). https://k3d.io/stable/usage/registries/
- The Docker daemon automatically treats registries on 127.0.0.0/8 as insecure (plain HTTP allowed). https://docs.docker.com/reference/cli/dockerd/
- `k3d image import` copies images from Docker straight into the node; no registry is involved. https://k3d.io/stable/usage/commands/k3d_image_import/

| | GHCR from Jenkins | k3d-managed local registry | Direct load (`k3d image import`) |
|---|---|---|---|
| Meets "push to a registry" | Yes | Yes | No |
| Tagged by commit SHA | Yes | Yes | Yes |
| Secret needed in Jenkins | Classic PAT with `write:packages` | None | None |
| Cluster pull | Internet; imagePullSecret unless every package is switched to public by hand (13 packages) | Local, no secret | Already on the node |
| Speed and reliability | 13 pushes over the home uplink per merge; 01-fine-tuning.md notes a 1.1 GB layer can hit GHCR's upload timeout | Local disk speed, works offline | Fastest |
| Evidence for markers | Packages tab on GitHub | `curl http://localhost:5000/v2/_catalog` and `/v2/<name>/tags/list` (standard registry API; not re-read today) | `crictl images` on the node |

Recommendation: the k3d-managed local registry for the Jenkins pipeline. It is a real registry, images are tagged with `$GIT_COMMIT`, there is no token or pull secret to leak, and the demo does not depend on the uplink. If the team also wants images visible on GitHub, add an optional job in GitHub Actions on pushes to `main` that logs in with `GITHUB_TOKEN` (`permissions: packages: write`) and pushes to GHCR; that needs no PAT. https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry

---

## 8. GitHub Actions

### 8.1 Action versions and pins

| Action | Current major | Latest tag | Commit SHA of that tag | Source |
|---|---|---|---|---|
| actions/checkout | v7 | v7.0.1 | `3d3c42e5aac5ba805825da76410c181273ba90b1` | https://github.com/actions/checkout/releases |
| actions/setup-python | v7 | v7.1.0 | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` | https://github.com/actions/setup-python/releases |
| actions/setup-node | v7 | v7.2.0 | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` | https://github.com/actions/setup-node/releases |
| docker/setup-buildx-action | v4 | v4.4.1 | `f87e5991a6d7451dcb8d9637bfbc97413f497069` | https://github.com/docker/setup-buildx-action/releases |
| docker/build-push-action | v7 | v7.4.0 | `c3c9e263c25d99ce0380d002d59b67737d91b0dc` | https://github.com/docker/build-push-action/releases |
| docker/login-action | v4 | v4.8.0 | `8aa5831fb8d48d8f76594c7ddde61ae58019f550` | https://github.com/docker/login-action/releases |
| aquasecurity/trivy-action | v0 | v0.36.0 | `ed142fd0673e97e23eac54620cfb913e5ce36c25` | https://github.com/aquasecurity/trivy-action/releases |

SHAs were read from `https://api.github.com/repos/<owner>/<repo>/commits/<tag>` on 2026-12-04. Re-check each with `git ls-remote https://github.com/<owner>/<repo> <tag>` before committing the workflow. The Docker actions (v4 / v7) and setup-python from v6 run on Node 24 and need Actions runner v2.327.1 or later; this matters only for self-hosted runners. https://github.com/docker/build-push-action/releases , https://github.com/actions/setup-python/releases

### 8.2 Trivy: the 2026 incident and safe use

- Advisory GHSA-69fq-xp46-6x23 (CVE-2026-33634, critical): on 19 March 2026 an attacker with compromised credentials published a malicious Trivy v0.69.4, force-pushed 76 of 77 version tags of `aquasecurity/trivy-action` to credential-stealing code, and replaced all 7 tags of `aquasecurity/setup-trivy`. On 22 March malicious `v0.69.5` and `v0.69.6` images were pushed to Docker Hub. Exposure window for trivy-action: 19 March about 17:43 UTC to 20 March about 05:40 UTC. https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23
- Affected: trivy-action tags 0.0.1 to 0.34.2. Listed as safe at the time: trivy v0.69.2 and v0.69.3, trivy-action v0.35.0, setup-trivy v0.2.6. https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23
- Advice in the advisory: "Pin GitHub Actions to full, immutable commit SHA hashes, don't use mutable version tags." Aqua's write-up adds that GitHub's immutable-release marker does not stop a tag from being force-pushed. https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23 , https://www.aquasec.com/blog/trivy-supply-chain-attack-what-you-need-to-know
- After the incident all tags were re-created with a `v` prefix; `v0.35.0` duplicates the uncompromised `0.35.0`. https://github.com/aquasecurity/trivy-action/releases
- Current state: trivy-action v0.36.0 (22 Apr 2026). Its `action.yaml` pins its own dependencies by SHA (setup-trivy at `3fb12ec12f41e471780db15c232d5dd185dcb514`, v0.2.6, and actions/cache v5.0.5) and defaults to Trivy v0.70.0. Latest Trivy is v0.77.0 (2026-12-01). https://raw.githubusercontent.com/aquasecurity/trivy-action/ed142fd0673e97e23eac54620cfb913e5ce36c25/action.yaml , https://github.com/aquasecurity/trivy/releases

Safe pattern: pin the action by full SHA, set the Trivy version explicitly, give the job a read-only token and no secrets. Inputs used below are from the action's README. https://github.com/aquasecurity/trivy-action

### 8.3 Manifest validation with kubeconform

- kubeconform v0.8.0 (2026-06-04); Linux asset `kubeconform-linux-amd64.tar.gz`. https://github.com/yannh/kubeconform/releases
- Flags: `-strict`, `-summary`, `-kubernetes-version`, `-ignore-missing-schemas`, `-schema-location`, `-skip`; reads files, directories or stdin. Default schemas come from `yannh/kubernetes-json-schema`; CRD schemas can be added from `datreeio/CRDs-catalog`. https://raw.githubusercontent.com/yannh/kubeconform/master/Readme.md
- A schema set for exactly v1.35.11 exists (`v1.35.11-standalone-strict`, HTTP 200). https://raw.githubusercontent.com/yannh/kubernetes-json-schema/master/v1.35.11-standalone-strict/deployment-apps-v1.json
- The `HelmChartConfig` in section 2 is a k3s custom resource with no schema in the default location; keep it outside the validated folder or pass `-ignore-missing-schemas`.

### 8.4 Matrix build with layer caching

- GitHub cache backend: `cache-from: type=gha` and `cache-to: type=gha,mode=max`. With several images, each build overwrites the previous one's cache unless every image gets its own `scope`. https://docs.docker.com/build/ci/github-actions/cache/ , https://docs.docker.com/build/cache/backends/gha/
- Only GitHub Cache API v2 is supported (Buildx v0.21.0 or newer, BuildKit v0.20.0 or newer); the current actions satisfy this. https://docs.docker.com/build/ci/github-actions/cache/
- Cache storage is 10 GB per repository; entries unused for 7 days are removed; over the limit the least recently used are evicted. https://docs.github.com/en/billing/concepts/product-billing/github-actions , https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching
- A pull-request run can read caches from its own ref and from the default branch, but caches it writes are scoped to that pull request. To make caching useful, also run the build job on pushes to `main` so the default-branch cache stays warm. https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching
- Thirteen `mode=max` caches can approach 10 GB. Share one base stage across services, or use `mode=min` for the large images. ESTIMATE.

### 8.5 Workflow skeleton (`.github/workflows/ci.yml`)

```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]            # keeps the default-branch build cache warm
permissions:
  contents: read
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  lint-type:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1   # v7.0.1
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements-dev.txt
      - run: ruff check . && mypy services

  unit-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements-dev.txt
      - run: pytest -m "not retrieval_gate"

  ui-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - uses: actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce  # v7.2.0
        with: { node-version: 22, cache: npm, cache-dependency-path: ui/package-lock.json }
      - run: npm ci && npm test -- --run
        working-directory: ui

  retrieval-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements-dev.txt
      - run: pytest -m retrieval_gate

  images:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        service: [gateway, profile, orchestrator, tool-layer]   # list all 13 module folders
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069  # v4.4.1
      - uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc    # v7.4.0
        with:
          context: services/${{ matrix.service }}
          load: true                      # keep the image on the runner for the scan; nothing is pushed
          push: false
          tags: local/${{ matrix.service }}:${{ github.sha }}
          cache-from: type=gha,scope=${{ matrix.service }}
          cache-to: type=gha,mode=max,scope=${{ matrix.service }}
      - uses: aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25   # v0.36.0
        with:
          image-ref: local/${{ matrix.service }}:${{ github.sha }}
          version: v0.77.0                # explicit; bump deliberately
          format: table
          exit-code: "1"
          ignore-unfixed: true
          vuln-type: os,library
          severity: CRITICAL,HIGH

  k8s-validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - name: Install kubeconform v0.8.0
        run: |
          curl -fsSL -o kc.tgz https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz
          # record the tarball's sha256 once and verify it here with: echo "<sha256>  kc.tgz" | sha256sum --check
          tar -xzf kc.tgz kubeconform
      - run: kubectl kustomize k8s/overlays/local | ./kubeconform -strict -summary -kubernetes-version 1.35.11 -

  ci-ok:                                  # the single required status check
    if: always()
    needs: [lint-type, unit-tests, ui-tests, retrieval-gate, images, k8s-validate]
    runs-on: ubuntu-latest
    steps:
      - run: |
          echo '${{ toJSON(needs.*.result) }}' | grep -Eq 'failure|cancelled|skipped' && exit 1 || exit 0
```

The Python, Node, ruff, mypy, pytest and npm lines are placeholders for the project's own tooling; versions there are not researched in this file. `kubectl` being preinstalled on `ubuntu-latest` is UNVERIFIED today.

Why a `ci-ok` job: matrix jobs report as separate checks (one per service), a job skipped by a condition reports Success, and a workflow skipped by path or branch filters leaves its required checks Pending, which blocks merging. Requiring one aggregate job avoids all three problems; do not put `paths:` filters on this workflow. https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks

### 8.6 Cost

- Standard GitHub-hosted runners are free for public repositories; self-hosted runners are free as well. https://docs.github.com/en/billing/concepts/product-billing/github-actions
- If the repository is made private: GitHub Free includes $12 of compute per month (GitHub Pro $18), billed at $0.006 per minute for a 2-core Linux runner, which works out to 2,000 Linux minutes. A 13-image matrix on every pull request would use that quickly. https://docs.github.com/en/billing/concepts/product-billing/github-actions , https://docs.github.com/en/get-started/learning-about-github/githubs-plans

---

## 9. Branch protection on a personal-account repository

Plan rules

- Classic protected branches: available in public repositories on GitHub Free; private repositories need GitHub Pro, Team or Enterprise. https://docs.github.com/en/rest/branches/branch-protection , https://raw.githubusercontent.com/github/docs/main/data/reusables/gated-features/protected-branches.md
- Rulesets: the same split, public repositories on GitHub Free, private ones from GitHub Pro upward. https://raw.githubusercontent.com/github/docs/main/data/reusables/gated-features/repo-rules.md
- For a personal account, GitHub Pro is the plan that adds protected branches and required reviewers to private repositories. https://docs.github.com/en/get-started/learning-about-github/githubs-plans
- So: a public repository needs no paid plan. A private one needs GitHub Pro on the owner's account.

Behaviour to know

- Classic rules do not apply to repository admins unless that is switched on, and the owner is an admin, so enable enforcement for admins. Bypass lists and push restrictions for named users exist only for organisation-owned repositories. https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches
- Several rulesets can apply at once, and anyone with read access can see the active rulesets, which lets the markers view the rule without admin rights. https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets
- In the settings UI a status check can be picked only if it has completed successfully in the repository within the past seven days; run the workflow once first. https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks
- A pull request author cannot approve their own pull request, so the one required approval must come from another collaborator (not re-read today).

Option A: ruleset (recommended, visible to the markers). Body shape from https://docs.github.com/en/rest/repos/rules

```bash
gh api -X POST repos/OWNER/REPO/rulesets \
  -H "Accept: application/vnd.github+json" --input - <<'JSON'
{
  "name": "protect-main",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": { "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] } },
  "rules": [
    { "type": "deletion" },
    { "type": "non_fast_forward" },
    { "type": "pull_request",
      "parameters": {
        "required_approving_review_count": 1,
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": false,
        "require_last_push_approval": false,
        "required_review_thread_resolution": true
      } },
    { "type": "required_status_checks",
      "parameters": {
        "strict_required_status_checks_policy": true,
        "do_not_enforce_on_create": false,
        "required_status_checks": [ { "context": "ci-ok" } ]
      } }
  ]
}
JSON

gh api repos/OWNER/REPO/rulesets            # list, to confirm
```

Option B: classic branch protection. Body shape and the four required keys from https://docs.github.com/en/rest/branches/branch-protection

```bash
gh api -X PUT repos/OWNER/REPO/branches/main/protection \
  -H "Accept: application/vnd.github+json" --input - <<'JSON'
{
  "required_status_checks": { "strict": true, "contexts": ["ci-ok"] },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "dismiss_stale_reviews": true
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
JSON

gh api repos/OWNER/REPO/branches/main/protection   # read back, to confirm
```

Notes

- `restrictions` is `null` because user and team restrictions exist only for organisation-owned repositories. `contexts` is marked as closing down in favour of `checks: [{ "context": "ci-ok" }]`; the documented example still uses `contexts`.
- The `gh api` wrappers are my construction around the documented REST calls; they were not run.
- Use one option, not both. The required check name must match the job name exactly (`ci-ok`).
- `strict` forces branches to be up to date with `main` before merging; set it to `false` if the rebasing becomes a nuisance for three people.

---

## Recommendation (pinned versions, as of 2026-12-04)

| Area | Choice | Pin |
|---|---|---|
| Cluster | k3d, one server node, config file in the repo | k3d v5.9.0, `rancher/k3s:v1.35.11-k3s1` |
| NetworkPolicy enforcement | k3s embedded controller (kube-router library); no extra CNI | part of k3s |
| Ingress | Traefik bundled with k3s, plain `Ingress` with `ingressClassName: traefik`, `readTimeout: "0s"` on the `web` entry point through a `HelmChartConfig` | Traefik v3.7.19 |
| Metrics / HPA | bundled metrics-server, `autoscaling/v2` HPA on the gateway, 1 to 3 replicas | metrics-server v0.9.1 |
| Storage | default `local-path` StorageClass for the StatefulSet PVCs | local-path-provisioner v0.0.37 |
| WSL2 | raise memory to 10 GB, keep 6 processors, 4 GB swap | `.wslconfig` |
| Jenkins | custom image with Docker CLI, buildx plugin and kubectl; JCasC; host Docker socket; attached to the cluster's Docker network | `jenkins/jenkins:2.580.3-lts-jdk21`, kubectl v1.35.11, JCasC plugin 2153.v419360f1db_66 |
| Registry | k3d-managed local registry; push to `localhost:5000`, pull as `k3d-registry.localhost:5000`; tag = full commit SHA | created by k3d v5.9.0 |
| GitHub Actions | actions pinned by commit SHA (table in 8.1); matrix build with per-service `gha` cache scope; Trivy through the SHA-pinned action; kubeconform; one aggregate `ci-ok` check | checkout v7.0.1, setup-python v7.1.0, setup-node v7.2.0, setup-buildx v4.4.1, build-push v7.4.0, trivy-action v0.36.0 with Trivy v0.77.0, kubeconform v0.8.0 |
| Branch protection | public repository, ruleset on the default branch: pull request, 1 approval, required check `ci-ok`, no force push, no deletion, no bypass | REST `POST /repos/{owner}/{repo}/rulesets` |

Order of work that removes the most risk first: create the cluster and apply the four NetworkPolicies with two dummy pods (proves enforcement on this machine); curl an SSE stream through Traefik for more than 60 seconds; start Jenkins and run `kubectl get nodes` from inside it; only then build out the rest.

## UNVERIFIED and ESTIMATE items

UNVERIFIED

1. Nothing in this file was executed. In particular, NetworkPolicy enforcement by k3s inside k3d on WSL2, `ipBlock` with `except`, and the Jenkins-to-cluster path are documented behaviour, not tested behaviour.
2. Whether Traefik's 60 s entry-point `readTimeout` cuts a browser SSE stream over HTTP/1.1. The documented case is a gRPC stream (issue 10652). 03, section 6.3 states that SSE works with the defaults; test it, and keep the explicit `"0s"` setting.
3. That `kubectl apply` of the `HelmChartConfig` behaves the same as placing the file in the k3s manifests directory (the docs describe the file method).
4. The Docker network name `k3d-idea`, the load balancer listening on 6443 inside that network, and the exact `server:` line format in the k3d kubeconfig. The TLS SAN for `k3d-idea-serverlb` is read from k3d source, not from docs.
5. IngressClass name `traefik` on k3s (confirmed only for the minikube addon). Check with `kubectl get ingressclass`.
6. Compatibility of k3d v5.9.0 with k3s 1.36 or 1.37 images; 1.35 was chosen because k3d's docs use that line.
7. The local kubectl, Docker and minikube versions (WSL was stopped).
8. ingress-nginx version shipped by minikube v1.37.0; kind needing `--kubelet-insecure-tls` for metrics-server; default StorageClass names on minikube and kind.
9. Job DSL `cpsScm` syntax; current Jenkins plugin versions; triggers being registered only after the first run; `GIT_COMMIT` being set by the Git plugin.
10. `kubectl` being preinstalled on `ubuntu-latest`; the registry HTTP API paths `/v2/_catalog` and `/v2/<name>/tags/list`.
11. A pull request author not being able to approve their own pull request; removing `spec.replicas` when an HPA manages the Deployment.
12. The llama.cpp server README currently lists the `--port` default as 9931 where older versions used 8080; always pass `--host 0.0.0.0 --port 8080` explicitly, as the README's Docker example does. https://raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README.md
13. Commit SHAs in 8.1 were read once from the GitHub API; confirm with `git ls-remote` before use.

ESTIMATE

1. Every row of the idle memory table in section 5 except where a published figure is quoted, and all peak figures.
2. Idle memory of minikube, kind and k3d control planes and of Calico and Cilium in section 1.2.
3. The CPU needed to trigger the HPA in section 4.
4. Thirteen `mode=max` build caches approaching the 10 GB cache allowance.
