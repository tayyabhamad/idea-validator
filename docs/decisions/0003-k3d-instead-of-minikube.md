# 0003. Local cluster on k3d (k3s) instead of minikube

Status: accepted (2026-12-04)

## Context

The whole system must run on Kubernetes on one laptop with about 16 GB of memory, inside WSL2.
The deployment is marked on a working NetworkPolicy, an Ingress, a HorizontalPodAutoscaler, a rollout
and rollback, and images tagged by commit and pushed to a registry by Jenkins.
Details and sources are in `docs/research/04-platform.md`.

## Options

1. minikube with the Docker driver, plus Calico for NetworkPolicy, the ingress add-on, the metrics-server
   add-on and the registry add-on.
2. kind, plus a CNI that enforces NetworkPolicy, an ingress controller and metrics-server installed by hand.
3. k3d, which runs k3s in Docker.

## Decision

Option 3: k3d v5.9.0 with k3s v1.35.11. k3s ships with NetworkPolicy enforcement, the Traefik ingress
controller, metrics-server and a local-path storage class, so none of them is a separate install, and its
idle memory use is the lowest of the three. k3d also creates a local image registry that the cluster
can pull from. The ingress-nginx project was archived in March 2026, which removed the usual reason to
prefer the minikube ingress add-on.

## Consequences

- The cluster definition is one file (`k8s/k3d/cluster.yaml`) and is created by one script.
- Server-Sent Events need Traefik's read timeout lifted, which is done with a `HelmChartConfig` manifest.
- Jenkins runs as a container on the same Docker network as the cluster and uses a kubeconfig that points
  at the k3d load balancer.
- Manifests use only standard Kubernetes resources, so they are not tied to k3s.
- Requests and limits are set from `kubectl top` measurements because memory is the tight resource.
