#!/usr/bin/env python3
"""Static checks on the platform files. Runs without Docker, kubectl or a cluster.

Usage:
    python scripts/validate_manifests.py                   check the files in the repository
    python scripts/validate_manifests.py --strict          a Dockerfile that does not exist yet is an error
    python scripts/validate_manifests.py --rendered FILE   check real `kubectl kustomize` output (CI does this)

What is checked (default mode):
    - every YAML file under k8s/, .github/ and jenkins/, and docker-compose.yml, parses
    - scripts/services.txt, and for every service in it: a Deployment and a Service that match
    - every workload: pinned image (never "latest"), requests and limits, non-root, and for
      long-running ones a liveness probe on /health and a readiness probe on /ready
    - update strategies, StatefulSets with volume claims, CronJobs, the one-off Jobs
    - every variable of libs/common/ivcommon/settings.py is set, service addresses point at real
      Services and ports, secrets are only referenced (never written), files are mounted at
      /config, /rubrics and /prompts and the mirror in k8s/base/files is up to date
    - NetworkPolicy (default deny, DNS, same namespace, internet only for app=tool-layer),
      the HorizontalPodAutoscaler, the single Ingress
    - the GitHub workflow (actions pinned by commit SHA, ci-ok needs every job), both compose
      files, the Jenkins files, the Dockerfiles, and every shell script (LF, strict mode, bash -n)

With --rendered, the object checks run on the output of kustomize instead of an emulation of it.

Exit code: 0 no errors, 1 at least one error. Warnings do not fail the run.
Needs PyYAML (it is in requirements-dev.txt).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
NAMESPACE = "idea-validator"
PLACEHOLDER = "IMAGE_TAG_PLACEHOLDER"
OWN_PREFIX = "idea-validator/"
REGISTRY = "k3d-registry.localhost:5000/"
SECRET_NAME = "iv-secrets"
SECRET_KEYS = ("OPENROUTER_API_KEY", "GITHUB_TOKEN", "PRODUCTHUNT_TOKEN", "POSTGRES_PASSWORD", "JWT_SECRET", "DATABASE_URL")
DATASTORES = ("postgres", "redis", "qdrant")
CRONJOBS = ("scout-hn", "scout-github", "scout-yc", "ingestion")
JOB_DIRS = {"evaluation": "k8s/jobs/evaluation", "model-import": "k8s/jobs/model-import"}
FILE_MOUNTS = {"/config": "iv-config", "/rubrics": "iv-rubrics", "/prompts": "iv-prompts"}
INTERNET_LABEL = ("app", "tool-layer")
# Services that are not this project's Python code: no iv-env, no file mounts.
FOREIGN_SERVICES = ("ui", "model-server")
# llama.cpp has one endpoint: /health answers 503 while the model loads and 200 when it can serve.
READINESS_PATH = {"model-server": "/health"}
REQUIRED_SCRIPTS = (
    "cluster_up.sh", "cluster_down.sh", "create_secrets.sh", "build_images.sh", "push_images.sh", "deploy.sh",
    "smoke_test.sh", "netpol_test.sh", "rollout_demo.sh", "measure_resources.sh", "check_eval.sh", "import_model.sh",
)
WORKLOAD_KINDS = ("Deployment", "StatefulSet", "CronJob", "Job", "DaemonSet")
TOKEN_PATTERNS = {
    "an OpenRouter key": re.compile(r"sk-or-v1-[0-9a-f]{16,}"),
    "a GitHub token": re.compile(r"\b(ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}"),
    "an AWS key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "a private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "a password in a URL": re.compile(r"://[^/\s:@${}]+:[^/\s:@${}<>]{3,}@"),
}


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.notes: list[str] = []
        self.sections: list[list[Any]] = []  # [title, passed, failed]

    def section(self, title: str) -> None:
        self.sections.append([title, 0, 0])

    def check(self, ok: Any, message: str) -> bool:
        if ok:
            self.sections[-1][1] += 1
        else:
            self.sections[-1][2] += 1
            self.errors.append(f"[{self.sections[-1][0]}] {message}")
        return bool(ok)

    def warn(self, message: str) -> None:
        self.warnings.append(f"[{self.sections[-1][0]}] {message}")

    def note(self, message: str) -> None:
        self.notes.append(message)

    def print(self) -> int:
        for title, passed, failed in self.sections:
            status = "FAIL" if failed else "ok"
            print(f"  {status:<4} {title:<34} {passed} passed" + (f", {failed} failed" if failed else ""))
        for label, items in (("NOTE", self.notes), ("WARNING", self.warnings), ("ERROR", self.errors)):
            for item in items:
                print(f"{label}: {item}")
        passed = sum(section[1] for section in self.sections)
        print(f"validate_manifests: {passed} checks passed, {len(self.warnings)} warning(s), {len(self.errors)} error(s)")
        return 1 if self.errors else 0


# --------------------------------------------------------------------------------------- helpers


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_yaml_docs(path: Path) -> list[Any]:
    return [doc for doc in yaml.safe_load_all(read_text(path)) if doc is not None]


def name_of(obj: dict[str, Any]) -> str:
    return str((obj.get("metadata") or {}).get("name", ""))


def find(objects: list[dict[str, Any]], kind: str, name: str | None = None) -> list[dict[str, Any]]:
    return [obj for obj in objects if obj.get("kind") == kind and (name is None or name_of(obj) == name)]


def pod_template(obj: dict[str, Any]) -> dict[str, Any]:
    spec = obj.get("spec") or {}
    if obj.get("kind") == "CronJob":
        spec = ((spec.get("jobTemplate") or {}).get("spec")) or {}
    return spec.get("template") or {}


def pod_spec(obj: dict[str, Any]) -> dict[str, Any]:
    return pod_template(obj).get("spec") or {}


def pod_labels(obj: dict[str, Any]) -> dict[str, str]:
    return (pod_template(obj).get("metadata") or {}).get("labels") or {}


def containers(obj: dict[str, Any]) -> list[dict[str, Any]]:
    spec = pod_spec(obj)
    return list(spec.get("initContainers") or []) + list(spec.get("containers") or [])


def split_image(image: str) -> tuple[str, str, str]:
    """('registry/name', 'tag', 'digest'); tag and digest are '' when absent."""
    digest = ""
    if "@" in image:
        image, digest = image.split("@", 1)
    name, tag = image, ""
    if ":" in image.rsplit("/", 1)[-1]:
        name, tag = image.rsplit(":", 1)
    return name, tag, digest


def pinned_problem(image: str) -> str:
    """'' when a third-party image is pinned to a version, otherwise what is wrong."""
    _, tag, digest = split_image(image)
    if digest.startswith("sha256:"):
        return ""
    if not tag:
        return "has no tag"
    if tag in ("latest", "stable", "lts", "main", "master", "edge", "nightly"):
        return f"uses the moving tag '{tag}'"
    if not re.search(r"\d", tag):
        return f"tag '{tag}' is not a version"
    return ""


def env_names(container: dict[str, Any]) -> set[str]:
    return {str(item.get("name")) for item in container.get("env") or []}


def secret_refs(container: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """env name -> (secret name, key) for every env entry that reads a Secret."""
    refs = {}
    for item in container.get("env") or []:
        ref = ((item.get("valueFrom") or {}).get("secretKeyRef")) or None
        if ref:
            refs[str(item.get("name"))] = (str(ref.get("name")), str(ref.get("key")))
    return refs


def uses_env_configmap(container: dict[str, Any]) -> bool:
    return any(((item.get("configMapRef") or {}).get("name")) == "iv-env" for item in container.get("envFrom") or [])


def read_services() -> list[dict[str, str]]:
    rows = []
    for line in read_text(ROOT / "scripts" / "services.txt").splitlines():
        fields = line.split("#", 1)[0].split()
        if fields:
            rows.append(dict(zip(("name", "kind", "dockerfile", "context"), fields + [""] * 4, strict=False)))
    return rows


def find_bash() -> str | None:
    """A real bash. On Windows the WSL launcher (System32\\bash.exe) is skipped on purpose."""
    candidates: list[Path] = []
    for name in ("bash",):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            for parent in Path(git).resolve().parents:
                candidates += [parent / "bin" / "bash.exe", parent / "usr" / "bin" / "bash.exe"]
    for candidate in candidates:
        lowered = str(candidate).lower()
        if os.name == "nt" and ("system32" in lowered or "windowsapps" in lowered):
            continue
        if candidate.is_file():
            return str(candidate)
    return None


# ------------------------------------------------------------------------- reading the manifests


def apply_images(objects: list[dict[str, Any]], images: list[dict[str, Any]]) -> None:
    """What the kustomize `images:` field does: rename the image and set the tag."""
    table = {str(entry.get("name")): entry for entry in images}
    for obj in objects:
        if obj.get("kind") not in WORKLOAD_KINDS:
            continue
        for container in containers(obj):
            name, tag, _ = split_image(str(container.get("image", "")))
            entry = table.get(name)
            if entry:
                container["image"] = f"{entry.get('newName', name)}:{entry.get('newTag', tag)}"


def generated_configmaps(kustomization: dict[str, Any], folder: Path, report: Report) -> list[dict[str, Any]]:
    objects = []
    for generator in kustomization.get("configMapGenerator") or []:
        data: dict[str, str] = {}
        for literal in generator.get("literals") or []:
            key, _, value = str(literal).partition("=")
            data[key] = value
        for entry in generator.get("files") or []:
            key, _, source = str(entry).partition("=")
            if not source:
                key, source = Path(key).name, key
            report.check((folder / source).is_file(), f"{rel(folder)}: the generator of {generator.get('name')} lists a missing file {source}")
            report.check(
                re.fullmatch(r"[-._a-zA-Z0-9]+", key) is not None,
                f"{rel(folder)}: '{key}' is not a legal ConfigMap key (letters, digits, '-', '_', '.')",
            )
            data[key] = ""
        objects.append({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": generator.get("name")}, "data": data})
    return objects


def read_kustomize_dir(folder: Path, report: Report, used: set[Path], folders: set[Path]) -> list[dict[str, Any]]:
    """The objects of one kustomization: its resources (files and sub-folders) and generated ConfigMaps.
    `used` collects every manifest a kustomization refers to, `folders` every folder that was read."""
    path = folder / "kustomization.yaml"
    if not report.check(path.is_file(), f"{rel(folder)}/kustomization.yaml does not exist"):
        return []
    folders.add(folder.resolve())
    kustomization = load_yaml_docs(path)[0]
    objects: list[dict[str, Any]] = []
    for resource in kustomization.get("resources") or []:
        target = folder / str(resource)
        if target.is_dir():
            objects += read_kustomize_dir(target, report, used, folders)
        elif report.check(target.is_file(), f"{rel(path)}: resource '{resource}' does not exist"):
            used.add(target.resolve())
            objects += [doc for doc in load_yaml_docs(target) if isinstance(doc, dict)]
    for patch in kustomization.get("patches") or []:
        if "path" in patch:
            patch_file = folder / str(patch["path"])
            report.check(patch_file.is_file(), f"{rel(path)}: patch file '{patch['path']}' does not exist")
            used.add(patch_file.resolve())
    objects += generated_configmaps(kustomization, folder, report)
    apply_images(objects, kustomization.get("images") or [])
    return objects


def source_objects(report: Report) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """(objects of the local overlay, objects of each one-off Job folder), read from the repository."""
    report.section("kustomize files")
    overlay_dir = ROOT / "k8s" / "overlays" / "local"
    used: set[Path] = set()
    folders: set[Path] = set()
    main = read_kustomize_dir(overlay_dir, report, used, folders)
    overlay = load_yaml_docs(overlay_dir / "kustomization.yaml")[0] if (overlay_dir / "kustomization.yaml").is_file() else {}

    deployments = {name_of(obj) for obj in find(main, "Deployment")}
    for entry in overlay.get("replicas") or []:
        report.check(entry.get("name") in deployments, f"overlay: replicas lists '{entry.get('name')}', which is not a Deployment")
    replica_names = {entry.get("name") for entry in overlay.get("replicas") or []}
    report.check("gateway" not in replica_names, "overlay: replicas must not list gateway (its HorizontalPodAutoscaler owns the count)")
    report.check("model-server" not in replica_names, "overlay: replicas must not list model-server (deploy.sh and import_model.sh own the count)")

    base_images = set()
    for manifest in sorted((ROOT / "k8s" / "base").glob("*.yaml")) + sorted((ROOT / "k8s" / "jobs").glob("*/*.yaml")):
        for image in re.findall(r"(?m)^\s*image:\s*(idea-validator/\S+)", read_text(manifest)):
            base_images.add(image.split(":")[0])
            report.check(image.endswith(":" + PLACEHOLDER), f"{rel(manifest)}: image {image} must be written with the tag {PLACEHOLDER}")
    for entry in overlay.get("images") or []:
        report.check(entry.get("name") in base_images, f"overlay: images lists '{entry.get('name')}', which no manifest uses")
        report.check(str(entry.get("newName", "")).startswith(REGISTRY), f"overlay: image {entry.get('name')} is not taken from {REGISTRY}")
        report.check(entry.get("newTag") == PLACEHOLDER, f"overlay: image {entry.get('name')} must have newTag {PLACEHOLDER}")

    jobs = {}
    for job, job_dir in JOB_DIRS.items():
        jobs[job] = read_kustomize_dir(ROOT / job_dir, report, used, folders)
    for folder in sorted(folders):
        for manifest in sorted(folder.glob("*.yaml")):
            if manifest.name != "kustomization.yaml":
                report.check(manifest.resolve() in used, f"{rel(manifest)} is in a kustomize folder but no kustomization refers to it, so it is never deployed")
    sync = subprocess.run([sys.executable, str(ROOT / "scripts" / "sync_config.py"), "--check"], capture_output=True, text=True)
    report.check(
        sync.returncode == 0,
        "k8s/base/files is not in sync with config/, rubrics/ and prompts/: run `python scripts/sync_config.py` and commit the result",
    )
    return main, jobs


def rendered_objects(path: Path, report: Report) -> list[dict[str, Any]]:
    report.section("rendered output")
    text = read_text(path)
    objects = [doc for doc in yaml.safe_load_all(text) if isinstance(doc, dict)]
    report.check(objects, f"{path}: no objects")
    report.check(PLACEHOLDER not in text.replace(f"IMAGE_TAG: {PLACEHOLDER}", ""), f"{path}: {PLACEHOLDER} was not replaced with a tag")
    for obj in objects:
        if obj.get("kind") != "Namespace":
            namespace = (obj.get("metadata") or {}).get("namespace")
            report.check(namespace == NAMESPACE, f"{obj.get('kind')}/{name_of(obj)} is in namespace {namespace!r}, not {NAMESPACE}")
    return objects


# ----------------------------------------------------------------------------- checks on objects


def check_image(report: Report, where: str, image: str, rendered: bool) -> None:
    name, tag, _ = split_image(image)
    if name.startswith(OWN_PREFIX):
        report.check(False, f"{where}: image {image} is not mapped to the registry by an `images:` entry of its kustomization")
    elif name.startswith(REGISTRY):
        report.check(tag and tag != "latest", f"{where}: image {image} needs a tag that is not 'latest'")
        if not rendered:
            report.check(tag == PLACEHOLDER, f"{where}: image {image} must carry {PLACEHOLDER} (deploy.sh puts the commit SHA there)")
    else:
        problem = pinned_problem(image)
        report.check(not problem, f"{where}: image {image} {problem}")


def check_workload(report: Report, obj: dict[str, Any], service_names: set[str], rendered: bool) -> None:
    kind, name = str(obj.get("kind")), name_of(obj)
    spec = pod_spec(obj)
    pod_security = spec.get("securityContext") or {}
    report.check(spec.get("containers"), f"{kind}/{name}: no containers")
    for container in containers(obj):
        where = f"{kind}/{name} container '{container.get('name')}'"
        check_image(report, where, str(container.get("image", "")), rendered)

        resources = container.get("resources") or {}
        for group in ("requests", "limits"):
            for unit in ("cpu", "memory"):
                report.check((resources.get(group) or {}).get(unit), f"{where}: resources.{group}.{unit} is not set")

        security = container.get("securityContext") or {}
        report.check(
            security.get("runAsNonRoot", pod_security.get("runAsNonRoot")) is True, f"{where}: runAsNonRoot is not true"
        )
        uid = security.get("runAsUser", pod_security.get("runAsUser"))
        report.check(uid is None or (isinstance(uid, int) and uid > 0), f"{where}: runAsUser is {uid!r}; it must be a non-zero number")
        report.check(security.get("allowPrivilegeEscalation") is False, f"{where}: allowPrivilegeEscalation is not false")
        report.check(security.get("privileged") is not True, f"{where}: privileged must not be true")
        report.check("ALL" in ((security.get("capabilities") or {}).get("drop") or []), f"{where}: capabilities.drop does not contain ALL")

        if kind in ("Deployment", "StatefulSet", "DaemonSet"):
            liveness, readiness = container.get("livenessProbe"), container.get("readinessProbe")
            report.check(liveness, f"{where}: no livenessProbe")
            report.check(readiness, f"{where}: no readinessProbe")
            if kind == "Deployment" and name in service_names and liveness and readiness:
                live_path = (liveness.get("httpGet") or {}).get("path")
                ready_path = (readiness.get("httpGet") or {}).get("path")
                wanted = READINESS_PATH.get(name, "/ready")
                report.check(live_path == "/health", f"{where}: livenessProbe must be an HTTP GET of /health (is {live_path!r})")
                report.check(ready_path == wanted, f"{where}: readinessProbe must be an HTTP GET of {wanted} (is {ready_path!r})")

    if kind == "Deployment":
        strategy = (obj.get("spec") or {}).get("strategy") or {}
        if name == "model-server":
            report.check(strategy.get("type") == "Recreate", "Deployment/model-server: strategy must be Recreate (one copy of the model in memory)")
        else:
            unavailable = (strategy.get("rollingUpdate") or {}).get("maxUnavailable")
            report.check(
                strategy.get("type") == "RollingUpdate" and unavailable in (0, "0", "0%"),
                f"Deployment/{name}: strategy must be RollingUpdate with maxUnavailable 0",
            )
        selector = ((obj.get("spec") or {}).get("selector") or {}).get("matchLabels") or {}
        labels = pod_labels(obj)
        report.check(selector and all(labels.get(key) == value for key, value in selector.items()), f"Deployment/{name}: selector does not match the pod labels")


def check_services(report: Report, objects: list[dict[str, Any]], rows: list[dict[str, str]]) -> None:
    report.section("services")
    for row in rows:
        if row["kind"] != "service":
            continue
        name = row["name"]
        deployments, services = find(objects, "Deployment", name), find(objects, "Service", name)
        if not report.check(len(deployments) == 1, f"{name}: expected one Deployment named '{name}', found {len(deployments)}"):
            continue
        if not report.check(len(services) == 1, f"{name}: expected one Service named '{name}', found {len(services)}"):
            continue
        deployment, service = deployments[0], services[0]
        labels = pod_labels(deployment)
        selector = (service.get("spec") or {}).get("selector") or {}
        report.check(selector and all(labels.get(key) == value for key, value in selector.items()), f"{name}: the Service selector {selector} does not select the Deployment's pods {labels}")
        ports = {}
        for container in pod_spec(deployment).get("containers") or []:
            for port in container.get("ports") or []:
                ports[port.get("name")] = port.get("containerPort")
        for port in (service.get("spec") or {}).get("ports") or []:
            target = port.get("targetPort", port.get("port"))
            report.check(target in ports or target in ports.values(), f"{name}: Service targetPort {target!r} is not a container port of the Deployment")
        report.check(
            any(split_image(str(c.get("image", "")))[0].endswith("/" + name) for c in pod_spec(deployment).get("containers") or []),
            f"{name}: the Deployment does not run the image '{name}'",
        )


def check_workloads(report: Report, objects: list[dict[str, Any]], rows: list[dict[str, str]], rendered: bool) -> None:
    report.section("workloads")
    service_names = {row["name"] for row in rows if row["kind"] == "service"}
    for obj in objects:
        if obj.get("kind") in WORKLOAD_KINDS:
            check_workload(report, obj, service_names, rendered)

    report.section("data stores and scheduled work")
    services = {name_of(obj) for obj in find(objects, "Service")}
    for store in DATASTORES:
        sets = find(objects, "StatefulSet", store)
        if not report.check(len(sets) == 1, f"expected one StatefulSet named '{store}', found {len(sets)}"):
            continue
        spec = sets[0].get("spec") or {}
        claims = spec.get("volumeClaimTemplates") or []
        report.check(claims, f"StatefulSet/{store}: no volumeClaimTemplates (its data would be lost with the pod)")
        for claim in claims:
            size = ((((claim.get("spec") or {}).get("resources")) or {}).get("requests") or {}).get("storage")
            report.check(size, f"StatefulSet/{store}: the volume claim has no storage request")
        report.check(spec.get("serviceName") in services, f"StatefulSet/{store}: serviceName '{spec.get('serviceName')}' is not a Service")
        report.check(store in services, f"no Service named '{store}'")
    for cron in CRONJOBS:
        jobs = find(objects, "CronJob", cron)
        if not report.check(len(jobs) == 1, f"expected one CronJob named '{cron}', found {len(jobs)}"):
            continue
        spec = jobs[0].get("spec") or {}
        report.check(len(str(spec.get("schedule", "")).split()) == 5, f"CronJob/{cron}: schedule {spec.get('schedule')!r} is not five fields")
        report.check(spec.get("concurrencyPolicy") == "Forbid", f"CronJob/{cron}: concurrencyPolicy must be Forbid")
        report.check(pod_spec(jobs[0]).get("restartPolicy") in ("Never", "OnFailure"), f"CronJob/{cron}: restartPolicy must be Never or OnFailure")


def check_configuration(
    report: Report, objects: list[dict[str, Any]], rows: list[dict[str, str]], jobs: dict[str, list[dict[str, Any]]], rendered: bool
) -> None:
    report.section("configuration and secrets")
    configmaps = {name_of(obj): obj.get("data") or {} for obj in find(objects, "ConfigMap")}
    claims = {name_of(obj) for obj in find(objects, "PersistentVolumeClaim")}
    for name in ("iv-env", *FILE_MOUNTS.values()):
        report.check(configmaps.get(name), f"ConfigMap {name} is missing or empty")
    report.check(not find(objects, "Secret"), "a Secret is committed in the manifests; it must only be created by scripts/create_secrets.sh")

    service_names = {row["name"] for row in rows if row["kind"] == "service"}
    everything = objects + [obj for group in jobs.values() for obj in group]
    for obj in everything:
        if obj.get("kind") not in WORKLOAD_KINDS:
            continue
        kind, name = str(obj.get("kind")), name_of(obj)
        spec = pod_spec(obj)
        volumes = {volume.get("name"): volume for volume in spec.get("volumes") or []}
        for volume in volumes.values():
            if "configMap" in volume:
                target = volume["configMap"].get("name")
                report.check(target in configmaps, f"{kind}/{name}: volume '{volume.get('name')}' uses ConfigMap {target}, which is not generated")
                items = volume["configMap"].get("items") or []
                for item in items:
                    report.check(item.get("key") in configmaps.get(target, {}), f"{kind}/{name}: ConfigMap {target} has no key {item.get('key')!r}")
                # The keys of the file ConfigMaps are safe names ("demand_pain_v1.yaml"); only the
                # generated `items` lists give the files their real names ("demand_pain@v1.yaml").
                labelled = ((obj.get("metadata") or {}).get("labels") or {}).get("iv-files") == "mounted"
                if rendered and labelled and target in FILE_MOUNTS.values():
                    report.check(
                        len(items) == len(configmaps.get(target, {})),
                        f"{kind}/{name}: volume '{volume.get('name')}' lists {len(items)} of the {len(configmaps.get(target, {}))} files of {target}: "
                        "the patch in k8s/base/files was not applied",
                    )
            if "persistentVolumeClaim" in volume:
                claim = volume["persistentVolumeClaim"].get("claimName")
                report.check(claim in claims, f"{kind}/{name}: volume claim {claim} is not defined")
            report.check("secret" not in volume or volume["secret"].get("secretName") == SECRET_NAME, f"{kind}/{name}: volume '{volume.get('name')}' uses an unknown Secret")
        for container in containers(obj):
            where = f"{kind}/{name} container '{container.get('name')}'"
            for source in container.get("envFrom") or []:
                target = (source.get("configMapRef") or {}).get("name")
                report.check(target in configmaps, f"{where}: envFrom uses ConfigMap {target!r}, which is not generated")
                report.check("secretRef" not in source, f"{where}: envFrom must not load the whole Secret; name the keys it needs")
            for variable, (secret, key) in secret_refs(container).items():
                report.check(secret == SECRET_NAME and key in SECRET_KEYS, f"{where}: {variable} reads {secret}/{key}, which scripts/create_secrets.sh does not create")
            for item in container.get("env") or []:
                value = str(item.get("value", ""))
                looks_secret = re.search(r"PASSWORD|SECRET|TOKEN|API_KEY|DATABASE_URL", str(item.get("name", "")))
                report.check(not (looks_secret and value), f"{where}: {item.get('name')} has a literal value; it must come from the Secret")
            python_workload = kind in ("Deployment", "CronJob", "Job") and name not in FOREIGN_SERVICES and name != "model-import"
            if python_workload:
                report.check(uses_env_configmap(container), f"{where}: does not load the ConfigMap iv-env")
            if kind == "Deployment" and name in service_names and name not in FOREIGN_SERVICES:
                mounted = {mount.get("mountPath"): mount.get("name") for mount in container.get("volumeMounts") or []}
                for path, configmap in FILE_MOUNTS.items():
                    volume = volumes.get(mounted.get(path)) or {}
                    report.check((volume.get("configMap") or {}).get("name") == configmap, f"{where}: {path} is not mounted from the ConfigMap {configmap}")

    # Addresses in iv-env must point at a Service that exists, on a port it serves.
    service_ports = {name_of(obj): {port.get("port") for port in (obj.get("spec") or {}).get("ports") or []} for obj in find(objects, "Service")}
    for key, value in (configmaps.get("iv-env") or {}).items():
        match = re.fullmatch(r"[a-z]+://([a-z0-9-]+):(\d+)(/.*)?", str(value))
        if key.endswith("_URL") and report.check(match, f"iv-env: {key}={value} is not an address of the form scheme://service:port"):
            host, port = match.group(1), int(match.group(2))  # type: ignore[union-attr]
            report.check(port in service_ports.get(host, set()), f"iv-env: {key}={value}, but there is no Service '{host}' with port {port}")


def check_env_contract(report: Report, objects: list[dict[str, Any]], rows: list[dict[str, str]]) -> None:
    """settings.py and the code against what the manifests set. Needs the source tree."""
    report.section("environment variables")
    iv_env = next((obj.get("data") or {} for obj in find(objects, "ConfigMap", "iv-env")), {})
    settings_file = ROOT / "libs" / "common" / "ivcommon" / "settings.py"
    if not settings_file.is_file():
        report.warn("libs/common/ivcommon/settings.py not found: the variable names could not be compared")
        return
    wanted = re.findall(r'_env\(\s*"([A-Z][A-Z0-9_]*)"', read_text(settings_file))
    report.check(wanted, "no variables found in libs/common/ivcommon/settings.py")
    referenced = {variable for obj in objects if obj.get("kind") in WORKLOAD_KINDS for c in containers(obj) for variable in secret_refs(c)}
    for variable in wanted:
        if variable in SECRET_KEYS:
            report.check(variable in referenced, f"{variable} (settings.py) is a secret, but no workload reads it from {SECRET_NAME}")
        else:
            report.check(variable in iv_env, f"{variable} (settings.py) is not set in the ConfigMap iv-env")

    # A service whose code reads a secret must be given it, and nothing else should be.
    read_patterns = {
        "DATABASE_URL": r"settings\.database_url|[\"']DATABASE_URL[\"']",
        "JWT_SECRET": r"(getenv|environ(\.get)?)\s*[\(\[]\s*[\"']JWT_SECRET[\"']",
        "OPENROUTER_API_KEY": r"[\"']OPENROUTER_API_KEY[\"']|_env:\s*OPENROUTER_API_KEY",
        "GITHUB_TOKEN": r"(getenv|environ(\.get)?)\s*[\(\[]\s*[\"']GITHUB_TOKEN[\"']|_env:\s*GITHUB_TOKEN",
        "PRODUCTHUNT_TOKEN": r"(getenv|environ(\.get)?)\s*[\(\[]\s*[\"']PRODUCTHUNT_TOKEN[\"']|_env:\s*PRODUCTHUNT_TOKEN",
    }
    explicit: set[str] = set()
    for row in rows:
        if row["kind"] != "service" or row["name"] in FOREIGN_SERVICES:
            continue
        name = row["name"]
        deployment = next(iter(find(objects, "Deployment", name)), None)
        if deployment is None:
            continue
        given = {variable for c in containers(deployment) for variable in secret_refs(c)}
        explicit |= {variable for c in containers(deployment) for variable in env_names(c)}
        sources = sorted((ROOT / "services" / name).glob("src/**/*.py")) + sorted((ROOT / "services" / name).glob("migrations/**/*.py"))
        config_file = ROOT / "config" / f"{name}.yaml"
        code = "\n".join(read_text(path) for path in sources) + (read_text(config_file) if config_file.is_file() else "")
        if not sources:
            report.warn(f"services/{name} has no source yet: its secrets ({', '.join(sorted(given)) or 'none'}) could not be compared with the code")
            continue
        for variable, pattern in read_patterns.items():
            reads = re.search(pattern, code) is not None
            if reads:
                report.check(variable in given, f"services/{name} reads {variable}, but Deployment/{name} does not get it from {SECRET_NAME}")
            elif variable in given:
                report.warn(f"Deployment/{name} is given {variable}, but services/{name} does not seem to read it")

    # Variables the code reads that Kubernetes leaves at their defaults: listed, not judged.
    read_anywhere: set[str] = set()
    for folder in ("libs", "services", "jobs"):
        for path in (ROOT / folder).glob("*/src/**/*.py"):
            read_anywhere |= set(re.findall(r"(?:getenv|environ\.get|_env)\(\s*[\"']([A-Z][A-Z0-9_]*)[\"']", read_text(path)))
    unset = sorted(read_anywhere - set(iv_env) - set(SECRET_KEYS) - explicit)
    if unset:
        report.note("read by the code and left at its default in Kubernetes: " + ", ".join(unset))


def check_network(report: Report, objects: list[dict[str, Any]]) -> None:
    report.section("network policy")
    policies = find(objects, "NetworkPolicy")
    report.check(policies, "no NetworkPolicy")

    def selects_all(policy: dict[str, Any]) -> bool:
        return ((policy.get("spec") or {}).get("podSelector")) == {}

    def egress(policy: dict[str, Any]) -> list[dict[str, Any]]:
        return (policy.get("spec") or {}).get("egress") or []

    def types(policy: dict[str, Any]) -> list[str]:
        return (policy.get("spec") or {}).get("policyTypes") or []

    report.check(
        any(selects_all(p) and "Egress" in types(p) and not egress(p) for p in policies),
        "no default-deny policy (podSelector {}, policyTypes [Egress], no egress rules)",
    )
    dns = [
        p for p in policies
        if selects_all(p) and any({(port.get("protocol"), port.get("port")) for port in rule.get("ports") or []} >= {("UDP", 53), ("TCP", 53)} for rule in egress(p))
    ]
    report.check(dns, "no policy that allows DNS (UDP and TCP 53) for every pod")
    report.check(
        any(selects_all(p) and any({"podSelector": {}} in (rule.get("to") or []) for rule in egress(p)) for p in policies),
        "no policy that allows traffic between the pods of the namespace",
    )
    internet = [p for p in policies if any("ipBlock" in peer for rule in egress(p) for peer in rule.get("to") or [])]
    report.check(len(internet) == 1, f"exactly one policy may open the internet (ipBlock); found {len(internet)}")
    for policy in internet:
        selector = (policy.get("spec") or {}).get("podSelector") or {}
        report.check(
            selector == {"matchLabels": {INTERNET_LABEL[0]: INTERNET_LABEL[1]}},
            f"NetworkPolicy/{name_of(policy)}: internet egress must select only pods labelled {INTERNET_LABEL[0]}={INTERNET_LABEL[1]} (is {selector})",
        )
    for policy in policies:
        for rule in egress(policy):
            report.check(rule.get("to"), f"NetworkPolicy/{name_of(policy)}: an egress rule without `to` allows every destination")

    labelled = [f"{obj.get('kind')}/{name_of(obj)}" for obj in objects if obj.get("kind") in WORKLOAD_KINDS and pod_labels(obj).get(INTERNET_LABEL[0]) == INTERNET_LABEL[1]]
    report.check(labelled == ["Deployment/tools"], f"only Deployment/tools may carry the label {INTERNET_LABEL[0]}={INTERNET_LABEL[1]}; found {labelled}")

    entry = [p for p in policies if "Ingress" in types(p)]
    report.check(entry, "no policy that lets the ingress controller reach ui and gateway")


def check_scaling_and_ingress(report: Report, objects: list[dict[str, Any]]) -> None:
    report.section("autoscaling and ingress")
    autoscalers = find(objects, "HorizontalPodAutoscaler")
    report.check(len(autoscalers) == 1, f"expected one HorizontalPodAutoscaler, found {len(autoscalers)}")
    for hpa in autoscalers:
        spec = hpa.get("spec") or {}
        target = spec.get("scaleTargetRef") or {}
        report.check(hpa.get("apiVersion") == "autoscaling/v2", f"HorizontalPodAutoscaler/{name_of(hpa)}: apiVersion must be autoscaling/v2")
        report.check(target.get("kind") == "Deployment" and target.get("name") == "gateway", "the HorizontalPodAutoscaler must target Deployment/gateway")
        report.check(isinstance(spec.get("minReplicas"), int) and spec.get("maxReplicas", 0) > spec.get("minReplicas", 0), "HorizontalPodAutoscaler: maxReplicas must be above minReplicas")
        report.check(spec.get("metrics"), "HorizontalPodAutoscaler: no metrics")
    for gateway in find(objects, "Deployment", "gateway"):
        report.check("replicas" not in (gateway.get("spec") or {}), "Deployment/gateway must not set replicas (the HorizontalPodAutoscaler owns it)")
        for container in pod_spec(gateway).get("containers") or []:
            report.check(((container.get("resources") or {}).get("requests") or {}).get("cpu"), "Deployment/gateway needs a CPU request: the autoscaler measures use against it")
    for server in find(objects, "Deployment", "model-server"):
        report.check("replicas" not in (server.get("spec") or {}), "Deployment/model-server must not set replicas (deploy.sh and import_model.sh own it)")

    ingresses = find(objects, "Ingress")
    report.check(len(ingresses) == 1, f"expected exactly one Ingress, found {len(ingresses)}")
    service_ports = {name_of(obj): {port.get("port") for port in (obj.get("spec") or {}).get("ports") or []} for obj in find(objects, "Service")}
    for ingress in ingresses:
        spec = ingress.get("spec") or {}
        report.check(spec.get("ingressClassName") == "traefik", "Ingress: ingressClassName must be traefik (bundled with k3s)")
        routes = {}
        for rule in spec.get("rules") or []:
            for path in ((rule.get("http") or {}).get("paths")) or []:
                service = (path.get("backend") or {}).get("service") or {}
                routes[path.get("path")] = (service.get("name"), (service.get("port") or {}).get("number"))
        report.check(routes.get("/api", (None, None))[0] == "gateway", f"Ingress: /api must go to gateway (is {routes.get('/api')})")
        report.check(routes.get("/", (None, None))[0] == "ui", f"Ingress: / must go to ui (is {routes.get('/')})")
        for path, (service, port) in routes.items():
            report.check(port in service_ports.get(str(service), set()), f"Ingress: {path} goes to {service}:{port}, which is not a Service port")
        middlewares = str(((ingress.get("metadata") or {}).get("annotations") or {}).get("traefik.ingress.kubernetes.io/router.middlewares", ""))
        for reference in filter(None, middlewares.split(",")):
            match = re.fullmatch(rf"{NAMESPACE}-(.+)@kubernetescrd", reference.strip())
            report.check(match and find(objects, "Middleware", match.group(1)), f"Ingress: middleware '{reference}' is not defined in the namespace")


def check_jobs(report: Report, jobs: dict[str, list[dict[str, Any]]], rows: list[dict[str, str]], rendered: bool) -> None:
    report.section("one-off jobs")
    service_names = {row["name"] for row in rows if row["kind"] == "service"}
    for job, objects in jobs.items():
        found = find(objects, "Job", job)
        if not report.check(len(found) == 1, f"{JOB_DIRS[job]}: expected one Job named '{job}', found {len(found)}"):
            continue
        check_workload(report, found[0], service_names, rendered)
        report.check(pod_spec(found[0]).get("restartPolicy") in ("Never", "OnFailure"), f"Job/{job}: restartPolicy must be Never or OnFailure")
        report.check(pod_labels(found[0]).get(INTERNET_LABEL[0]) != INTERNET_LABEL[1], f"Job/{job} must not carry the internet label")


# ------------------------------------------------------------------- checks on files, not objects


def check_yaml_files(report: Report) -> None:
    report.section("YAML parses")
    files = [ROOT / "docker-compose.yml"]
    for folder in ("k8s", ".github", "jenkins"):
        files += sorted(path for pattern in ("*.yaml", "*.yml") for path in (ROOT / folder).rglob(pattern))
    for path in files:
        if not report.check(path.is_file(), f"{rel(path)} does not exist"):
            continue
        try:
            load_yaml_docs(path)
            report.check(True, "")
        except yaml.YAMLError as exc:
            report.check(False, f"{rel(path)} does not parse: {str(exc).splitlines()[0]}")
        report.check(b"\t" not in path.read_bytes().split(b"\n", 1)[0], f"{rel(path)}: starts with a tab")


def check_services_file(report: Report, rows: list[dict[str, str]], strict: bool) -> None:
    report.section("scripts/services.txt")
    names = [row["name"] for row in rows]
    report.check(rows, "no rows")
    report.check(len(names) == len(set(names)), "a name is listed twice")
    for row in rows:
        report.check(row["kind"] in ("service", "job"), f"{row['name']}: kind must be service or job, not '{row['kind']}'")
        report.check(row["dockerfile"] and row["context"], f"{row['name']}: four columns are needed (name kind dockerfile context)")
        report.check((ROOT / row["context"]).is_dir(), f"{row['name']}: build context {row['context']} does not exist")
        if not (ROOT / row["dockerfile"]).is_file():
            message = f"{row['dockerfile']} does not exist yet (image '{row['name']}' cannot be built)"
            if strict:
                report.check(False, message)
            else:
                report.warn(message)


def dockerfile_facts(path: Path) -> tuple[list[str], str]:
    """(external base images with ARG defaults filled in, USER of the last stage)."""
    arguments: dict[str, str] = {}
    stages: set[str] = set()
    bases: list[str] = []
    user = ""
    for raw in read_text(path).splitlines():
        line = raw.strip()
        if match := re.match(r"ARG\s+([A-Za-z_][A-Za-z0-9_]*)=(\S+)", line):
            arguments[match.group(1)] = match.group(2).strip("\"'")
        elif match := re.match(r"FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+[Aa][Ss]\s+(\S+))?", line):
            image = re.sub(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", lambda found: arguments.get(found.group(1), found.group(0)), match.group(1))
            if image not in stages and image != "scratch":
                bases.append(image)
            if match.group(2):
                stages.add(match.group(2))
            user = ""
        elif match := re.match(r"USER\s+(\S+)", line):
            user = match.group(1)
    return bases, user


def check_dockerfiles(report: Report, rows: list[dict[str, str]]) -> None:
    report.section("Dockerfiles")
    targets: list[tuple[str, Path, Path | None]] = [(row["name"], ROOT / row["dockerfile"], ROOT / row["context"]) for row in rows]
    targets.append(("model-import", ROOT / "services" / "model-server" / "import.Dockerfile", None))
    targets.append(("jenkins", ROOT / "jenkins" / "Dockerfile", ROOT / "jenkins"))
    for name, path, context in targets:
        if not path.is_file():
            continue
        text = read_text(path)
        bases, user = dockerfile_facts(path)
        report.check(bases, f"{rel(path)}: no FROM line")
        for base in bases:
            problem = pinned_problem(base)
            report.check(not problem, f"{rel(path)}: base image {base} {problem}")
        report.check(user and user.split(":")[0] not in ("root", "0"), f"{rel(path)}: the final stage must end as a non-root USER (is {user or 'not set'})")
        if name not in ("model-import", "jenkins"):
            report.check(len(re.findall(r"(?m)^FROM\s", text)) >= 2, f"{rel(path)}: must be a multi-stage build")
        if context is not None:
            ignore = path.with_name(path.name + ".dockerignore").is_file() or (context / ".dockerignore").is_file()
            report.check(ignore, f"{rel(path)}: no .dockerignore for its build context {rel(context)}")
    entrypoint = ROOT / "services" / "model-server" / "entrypoint.sh"
    if report.check(entrypoint.is_file(), "services/model-server/entrypoint.sh does not exist"):
        text = "\n".join(line for line in read_text(entrypoint).splitlines() if not line.lstrip().startswith("#"))  # code only
        for flag in ("--host 0.0.0.0", "--port 8080", "--cache-ram 0", "--parallel 1", "--ctx-size", "$MODEL_PATH"):
            report.check(flag in text, f"services/model-server/entrypoint.sh: '{flag}' is missing")


def check_workflow(report: Report) -> None:
    report.section("GitHub workflow")
    path = ROOT / ".github" / "workflows" / "pr-checks.yml"
    if not report.check(path.is_file(), ".github/workflows/pr-checks.yml does not exist"):
        return
    text = read_text(path)
    workflow = yaml.safe_load(text)
    triggers = workflow.get("on", workflow.get(True)) or {}  # YAML reads the key `on` as the boolean true
    report.check("pull_request" in triggers, "the workflow must run on pull_request")
    report.check("paths" not in (triggers.get("pull_request") or {}), "no `paths:` filter: a required check that never starts blocks the merge")
    report.check((workflow.get("permissions") or {}).get("contents") == "read", "permissions must be contents: read")

    note = ROOT / "docs" / "research" / "04-platform.md"
    researched = dict(re.findall(r"(?m)^\|\s*([\w.-]+/[\w.-]+)\s*\|.*?`([0-9a-f]{40})`", read_text(note))) if note.is_file() else {}
    uses = re.findall(r"(?m)^\s*(?:-\s*)?uses:\s*(\S+)", text)
    report.check(uses, "no actions are used")
    for reference in uses:
        action, _, version = reference.partition("@")
        pinned = report.check(re.fullmatch(r"[0-9a-f]{40}", version), f"action {reference} is not pinned by a full commit SHA")
        if pinned and researched:
            report.check(researched.get(action) == version, f"action {action} is pinned to a SHA that is not the one in docs/research/04-platform.md")

    jobs = workflow.get("jobs") or {}
    for job in ("lint", "unit", "ui", "retrieval-gate", "images", "k8s-validate", "ci-ok"):
        report.check(job in jobs, f"job '{job}' is missing")
    gate = jobs.get("ci-ok") or {}
    needs = gate.get("needs") or []
    needs = [needs] if isinstance(needs, str) else needs
    report.check(set(needs) == set(jobs) - {"ci-ok"}, f"ci-ok must need every other job; missing: {sorted(set(jobs) - {'ci-ok'} - set(needs))}")
    report.check("always()" in str(gate.get("if", "")), "ci-ok must have `if: always()`, or a failed job would skip it")
    wanted = {
        "ruff": "ruff check", "mypy": "-m mypy", "unit tests": "-m pytest", "retrieval gate": "pytest eval/retrieval",
        "UI lint": "npm run lint", "UI typecheck": "npm run typecheck", "UI tests": "npm test", "UI build": "npm run build",
        "layer cache": "cache-from: type=gha", "image tag by commit": "${{ github.sha }}", "Trivy on CRITICAL": "severity: CRITICAL",
        "Trivy fails the job": 'exit-code: "1"', "kustomize render": "kubectl kustomize", "kubeconform": "kubeconform -strict",
        "this script": "scripts/validate_manifests.py", "image list from services.txt": "scripts/ci_matrix.py",
    }
    for what, needle in wanted.items():
        report.check(needle in text, f"the workflow has no step for: {what} (expected `{needle}`)")
    report.check(not re.search(r"(?m)^\s*tags:.*:latest\s*$", text), "an image is tagged 'latest'")


def check_compose(report: Report, objects: list[dict[str, Any]], rows: list[dict[str, str]]) -> None:
    report.section("docker-compose.yml")
    path = ROOT / "docker-compose.yml"
    if not report.check(path.is_file(), "docker-compose.yml does not exist"):
        return
    compose = yaml.safe_load(read_text(path))
    services = compose.get("services") or {}
    iv_env = next((obj.get("data") or {} for obj in find(objects, "ConfigMap", "iv-env")), {})
    for store in DATASTORES:
        report.check(store in services, f"service '{store}' is missing")
    for row in rows:
        name = row["name"]
        service = services.get(name)
        if not report.check(service, f"service '{name}' is missing") or service is None:
            continue
        build = service.get("build") or {}
        build = {"context": build} if isinstance(build, str) else build
        context = Path(str(build.get("context", "."))).as_posix()
        dockerfile = (Path(context) / str(build.get("dockerfile", "Dockerfile"))).as_posix() if context != "." else str(build.get("dockerfile", "Dockerfile"))
        report.check(context == Path(row["context"]).as_posix() and dockerfile == row["dockerfile"], f"{name}: build ({context}, {dockerfile}) differs from scripts/services.txt ({row['context']}, {row['dockerfile']})")
        environment = service.get("environment") or {}
        if row["kind"] == "service":
            report.check(service.get("healthcheck"), f"{name}: no healthcheck")
        if name not in FOREIGN_SERVICES:
            for key, value in iv_env.items():
                expected = "dev" if key == "IMAGE_TAG" else value
                report.check(str(environment.get(key)) == str(expected), f"{name}: {key} is {environment.get(key)!r}; Kubernetes sets {expected!r}")
        for deployment in find(objects, "Deployment", name):
            for container in containers(deployment):
                for variable in secret_refs(container):
                    report.check(variable in environment, f"{name}: {variable} is set in Kubernetes (from the Secret) but not here")
    for name, service in services.items():
        if name in DATASTORES:
            report.check(service.get("healthcheck"), f"{name}: no healthcheck")
        image = str(service.get("image", ""))
        report.check(split_image(image)[1] not in ("", "latest"), f"{name}: image {image!r} needs a tag that is not 'latest'")
        if "build" not in service:
            problem = pinned_problem(image)
            report.check(not problem, f"{name}: image {image} {problem}")
        for key, value in (service.get("environment") or {}).items():
            if re.search(r"PASSWORD|SECRET|TOKEN|API_KEY|DATABASE_URL", str(key)):
                report.check(value in (None, "") or "${" in str(value), f"{name}: {key} must come from .env (${{...}}), not be written in the file")


def check_shell(report: Report) -> None:
    report.section("shell scripts")
    scripts = sorted((ROOT / "scripts").glob("*.sh")) + sorted((ROOT / "jenkins").glob("*.sh")) + sorted((ROOT / "services" / "model-server").glob("*.sh"))
    present = {path.name for path in scripts if path.parent.name == "scripts"}
    for name in REQUIRED_SCRIPTS:
        report.check(name in present, f"scripts/{name} does not exist")
    bash = find_bash()
    if bash is None:
        report.warn("bash was not found, so `bash -n` was not run on the shell scripts")
    for path in scripts:
        data = path.read_bytes()
        text = data.decode("utf-8")
        first = text.split("\n", 1)[0]
        posix_sh = first == "#!/bin/sh"
        report.check(b"\r" not in data, f"{rel(path)}: has Windows line endings (CRLF); it must be LF")
        report.check(first in ("#!/usr/bin/env bash", "#!/bin/sh"), f"{rel(path)}: first line must be '#!/usr/bin/env bash'")
        if path.name != "lib.sh":  # lib.sh is sourced; the script that sources it sets the mode
            report.check(("set -eu" if posix_sh else "set -euo pipefail") in text, f"{rel(path)}: 'set -euo pipefail' is missing")
            header = "\n".join(line for line in text.splitlines()[:40] if line.startswith("#"))
            report.check(re.search(r"(?i)usage", header), f"{rel(path)}: no usage comment at the top")
        if bash is not None:
            result = subprocess.run([bash, "-n", path.as_posix()], capture_output=True, text=True)
            report.check(result.returncode == 0, f"{rel(path)}: bash -n failed: {result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'syntax error'}")
    for path in sorted((ROOT / "scripts").glob("*.py")):
        try:
            compile(read_text(path), str(path), "exec")
            report.check(True, "")
        except SyntaxError as exc:
            report.check(False, f"{rel(path)}: {exc}")
    for folder in ("scripts", "jenkins", "services/model-server"):
        attributes = ROOT / folder / ".gitattributes"
        report.check(attributes.is_file() and "eol=lf" in read_text(attributes), f"{folder}/.gitattributes must force LF line endings")


def check_jenkins(report: Report) -> None:
    report.section("Jenkins")
    jenkinsfile = ROOT / "Jenkinsfile"
    if report.check(jenkinsfile.is_file(), "Jenkinsfile does not exist"):
        text = read_text(jenkinsfile)
        wanted = {
            "a declarative pipeline": "pipeline {", "disableConcurrentBuilds()": "disableConcurrentBuilds()", "pollSCM": "pollSCM(",
            "the nightly cron trigger": "cron(", "the boolean parameter that forces a failure": "booleanParam(name: 'FORCE_FAIL'",
            "the forced failure": "error(", "checkout": "checkout scm", "the commit SHA as the tag": "GIT_COMMIT",
            "the evaluation only on the timer": "triggeredBy 'TimerTrigger'", "the kubeconfig credential": "credentialsId: 'kubeconfig'",
        }
        for what, needle in wanted.items():
            report.check(needle in text, f"Jenkinsfile: {what} is missing (expected `{needle}`)")
        stages = re.findall(r"stage\('([^']+)'\)", text)
        order = ["Checkout", "Build images", "Push images", "Deploy", "Wait for rollouts", "Smoke test", "Nightly evaluation"]
        report.check(stages == order, f"Jenkinsfile: stages are {stages}; expected {order}")
        for script in re.findall(r"scripts/([a-z_]+\.sh)", text):
            report.check((ROOT / "scripts" / script).is_file(), f"Jenkinsfile calls scripts/{script}, which does not exist")
        report.check(":latest" not in text, "Jenkinsfile: an image is tagged 'latest'")

    for name in ("Dockerfile", "plugins.txt", "casc/jenkins.yaml", "docker-compose.yml", "start.sh"):
        report.check((ROOT / "jenkins" / name).is_file(), f"jenkins/{name} does not exist")
    dockerfile = ROOT / "jenkins" / "Dockerfile"
    if dockerfile.is_file():
        text = read_text(dockerfile)
        for tool in ("docker-ce-cli", "docker-buildx-plugin", "kubectl", "sha256sum --check", "jenkins-plugin-cli"):
            report.check(tool in text, f"jenkins/Dockerfile: {tool} is missing")
    plugins = ROOT / "jenkins" / "plugins.txt"
    if plugins.is_file():
        listed = {line.split(":")[0].strip() for line in read_text(plugins).splitlines() if line.strip() and not line.startswith("#")}
        for plugin in ("workflow-aggregator", "git", "configuration-as-code", "job-dsl", "credentials-binding", "plain-credentials"):
            report.check(plugin in listed, f"jenkins/plugins.txt: {plugin} is missing")
        unpinned = sorted(line.strip() for line in read_text(plugins).splitlines() if line.strip() and not line.startswith("#") and ":" not in line)
        if unpinned:
            report.warn(f"jenkins/plugins.txt: {len(unpinned)} plugin(s) have no version yet (the file says how to pin them)")
    casc = ROOT / "jenkins" / "casc" / "jenkins.yaml"
    if casc.is_file():
        text = read_text(casc)
        config = yaml.safe_load(text)
        report.check("pipelineJob(" in str(config.get("jobs")), "jenkins/casc/jenkins.yaml: the pipeline job is not defined")
        report.check("scriptPath('Jenkinsfile')" in text, "jenkins/casc/jenkins.yaml: the job must read the Jenkinsfile from the repository")
        report.check("${readFileBase64:/run/secrets/kubeconfig}" in text, "jenkins/casc/jenkins.yaml: the kubeconfig must be read from /run/secrets, never written here")
        for secret in re.findall(r"(?m)^\s*(?:password|secretBytes|privateKey|secret|token):\s*(.+)$", text):
            report.check("${" in secret, f"jenkins/casc/jenkins.yaml: a secret is written in the file ({secret.strip()[:12]}...)")
    compose = ROOT / "jenkins" / "docker-compose.yml"
    if compose.is_file():
        text = read_text(compose)
        report.check("/var/run/docker.sock:/var/run/docker.sock" in text, "jenkins/docker-compose.yml: the host Docker socket is not mounted")
        report.check("/run/secrets:ro" in text, "jenkins/docker-compose.yml: the secrets folder must be mounted read-only at /run/secrets")
        for service in (yaml.safe_load(text).get("services") or {}).values():
            report.check(not pinned_problem(str(service.get("image", ""))), "jenkins/docker-compose.yml: the image needs a version tag")


def check_cluster_files(report: Report) -> None:
    report.section("k3d cluster files")
    cluster = ROOT / "k8s" / "k3d" / "cluster.yaml"
    if report.check(cluster.is_file(), "k8s/k3d/cluster.yaml does not exist"):
        config = yaml.safe_load(read_text(cluster))
        report.check(str(config.get("apiVersion", "")).startswith("k3d.io/"), "k8s/k3d/cluster.yaml: not a k3d config file")
        report.check(not pinned_problem(str(config.get("image", ""))), f"k8s/k3d/cluster.yaml: the k3s image {config.get('image')!r} must be pinned")
        registries = config.get("registries") or {}
        report.check(registries.get("use") or registries.get("create"), "k8s/k3d/cluster.yaml: no local registry")
        report.check(any(":80" in str(port.get("port")) for port in config.get("ports") or []), "k8s/k3d/cluster.yaml: no host port mapped to the ingress (port 80)")
    traefik = ROOT / "k8s" / "k3d" / "traefik-config.yaml"
    if report.check(traefik.is_file(), "k8s/k3d/traefik-config.yaml does not exist"):
        config = yaml.safe_load(read_text(traefik))
        report.check(config.get("kind") == "HelmChartConfig" and name_of(config) == "traefik", "k8s/k3d/traefik-config.yaml: must be the HelmChartConfig named traefik")
        report.check("readTimeout" in str((config.get("spec") or {}).get("valuesContent")), "k8s/k3d/traefik-config.yaml: no read timeout setting (Server-Sent Events streams would be cut)")


def check_no_secrets(report: Report) -> None:
    report.section("no secrets in files")
    files = [ROOT / "docker-compose.yml", ROOT / "Jenkinsfile"]
    for folder in ("k8s", ".github", "jenkins", "scripts", "services/model-server"):
        files += [path for path in (ROOT / folder).rglob("*") if path.is_file() and "measurements" not in path.parts]
    for path in files:
        if not path.is_file() or rel(path).startswith("k8s/base/files/"):  # copies of other people's files
            continue
        try:
            text = read_text(path)
        except UnicodeDecodeError:
            continue
        for what, pattern in TOKEN_PATTERNS.items():
            report.check(not pattern.search(text), f"{rel(path)}: contains what looks like {what}")
    report.check(not list((ROOT / "k8s").rglob("*secret*.y*ml")), "a Secret manifest file is in k8s/")


# ------------------------------------------------------------------------------------------ main


def main() -> int:
    parser = argparse.ArgumentParser(description="Static checks on the platform files.")
    parser.add_argument("--strict", action="store_true", help="a Dockerfile that does not exist yet is an error")
    parser.add_argument("--rendered", type=Path, help="check this output of `kubectl kustomize k8s/overlays/local`")
    args = parser.parse_args()

    report = Report()
    rows = read_services()
    print(f"validate_manifests: {'rendered file ' + str(args.rendered) if args.rendered else 'repository ' + ROOT.as_posix()}")

    if args.rendered:
        objects = rendered_objects(args.rendered, report)
        jobs: dict[str, list[dict[str, Any]]] = {}
    else:
        check_yaml_files(report)
        if any(section[2] for section in report.sections):
            return report.print()  # nothing below can be trusted when a file does not parse
        check_services_file(report, rows, args.strict)
        objects, jobs = source_objects(report)

    check_services(report, objects, rows)
    check_workloads(report, objects, rows, bool(args.rendered))
    check_configuration(report, objects, rows, jobs, bool(args.rendered))
    check_network(report, objects)
    check_scaling_and_ingress(report, objects)

    if not args.rendered:
        check_jobs(report, jobs, rows, False)
        check_env_contract(report, objects, rows)
        check_dockerfiles(report, rows)
        check_workflow(report)
        check_compose(report, objects, rows)
        check_jenkins(report)
        check_cluster_files(report)
        check_shell(report)
        check_no_secrets(report)
    return report.print()


if __name__ == "__main__":
    sys.exit(main())
