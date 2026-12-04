# Jenkins for this project: the official LTS image plus the tools the pipeline calls
# (Docker CLI with buildx, kubectl, python3, curl). There is no Docker daemon in this image:
# the container uses the host's daemon through the mounted socket (see docker-compose.yml).
#
# Built and started by: bash jenkins/start.sh
FROM jenkins/jenkins:2.580.3-lts-jdk21

USER root

# Docker CLI and buildx from Docker's own apt repository (the Jenkins install guide's method).
# python3 runs scripts/sync_config.py and scripts/compare_baseline.py; curl runs the smoke test.
RUN export DEBIAN_FRONTEND=noninteractive \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl python3 \
 && install -m 0755 -d /etc/apt/keyrings \
 && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc \
 && chmod a+r /etc/apt/keyrings/docker.asc \
 && . /etc/os-release \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian ${VERSION_CODENAME} stable" \
      > /etc/apt/sources.list.d/docker.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends docker-ce-cli docker-buildx-plugin \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*

# kubectl of the cluster's version (k3s v1.35.11), checked against the published checksum.
ARG KUBECTL_VERSION=v1.35.11
RUN curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
 && curl -fsSLo /tmp/kubectl.sha256 "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl.sha256" \
 && echo "$(cat /tmp/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum --check \
 && chmod 0755 /usr/local/bin/kubectl \
 && rm /tmp/kubectl.sha256

USER jenkins

# Plugins are installed at build time, so the container starts without the setup wizard.
COPY --chown=jenkins:jenkins plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli -f /usr/share/jenkins/ref/plugins.txt

# Configuration as Code: the admin user, the credentials and the pipeline job. Read from the
# image at every start, so a rebuild is all a configuration change needs.
COPY --chown=jenkins:jenkins casc/jenkins.yaml /usr/share/jenkins/casc/jenkins.yaml
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/casc/jenkins.yaml
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false"
