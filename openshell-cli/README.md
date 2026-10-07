OpenShell CLI
=============
https://docs.nvidia.com/openshell/v0.0.116/about/installation

# curl -LsSf https://raw.githubusercontent.com/NVIDIA/OpenShell/main/install.sh | sh
# openshell --version

This will install:
openshell-0.1.2-1.fc44.x86_64
openshell-gateway-0.1.2-1.fc44.x86_64
openshell-prover-0.1.2-1.fc44.x86_64

To install CLI only, use the release tarball from here:
https://github.com/NVIDIA/OpenShell/releases
For example:
# curl -fLO https://github.com/NVIDIA/OpenShell/releases/download/v0.0.116/openshell-x86_64-unknown-linux-musl.tar.gz
# tar -xzf openshell-x86_64-unknown-linux-musl.tar.gz
# install -m 0755 openshell /usr/local/bin/openshell

To stop and remove unwanted install:
# rpm -qa | grep -i openshell
# systemctl --user disable --now openshell-gateway
# dnf remove --assumeno openshell-gateway openshell-prover   # dry run: read what it will remove
# dnf remove openshell-gateway openshell-prover 

# openshell gateway --help


OpenShell Gateway
=================
Installation Methods:
https://docs.nvidia.com/openshell/latest/kubernetes/openshift#install-openshell
https://docs.nvidia.com/openshell/latest/kubernetes/openshift#options-for-end-to-end-tls
https://docs.nvidia.com/openshell/latest/kubernetes/openshift#end-to-end-tls-using-pass-through-route-all-openshift-versions


Red Hat build of Agent Sandbox
==============================
https://github.com/openshift/kubernetes-sigs-agent-sandbox/

OpenShell actually uses the Agent Sandbox controller and its Custom Resource Definitions (sandboxes.agents.x-k8s.io) as a foundational dependency to provision stateful pods on Kubernetes.

While Agent Sandbox handles the Kubernetes lifecycle (stable identity, persistent storage, warm pools), OpenShell acts as the higher-level secure runtime, adding a supervisor, kernel-level access controls, and formal policy verification for AI agents.




