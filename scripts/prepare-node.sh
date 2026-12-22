#!/usr/bin/env bash
set -euo pipefail
trap 'echo "Node preparation failed on line $LINENO (status $?)" >&2' ERR

version=${1:-1.37.4}
proxy=${2:-}
[[ $version =~ ^1\.37\.[0-9]+$ ]]
[[ $EUID == 0 ]] || { echo "Run as root" >&2; exit 1; }
if [[ -n $proxy && ! $proxy =~ ^http://[a-zA-Z0-9.-]+:[0-9]+$ ]]; then
  echo "Proxy must be a credential-free http://host:port URL" >&2
  exit 2
fi
# A joined node must not have its runtime reconfigured.
if [[ -s /etc/kubernetes/kubelet.conf ]]; then
  kubeadm version -o short
  exit
fi

swapoff -a
sed -i '/^[[:space:]]*[^#[:space:]].*[[:space:]]swap[[:space:]]/s/^/# /' /etc/fstab
printf 'overlay\nbr_netfilter\n' > /etc/modules-load.d/k8s.conf
modprobe overlay
modprobe br_netfilter
cat > /etc/sysctl.d/99-kubernetes.conf <<'SYSCTL'
net.bridge.bridge-nf-call-iptables = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward = 1
SYSCTL
sysctl -p /etc/sysctl.d/99-kubernetes.conf

export DEBIAN_FRONTEND=noninteractive
apt_options=(-o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20)
if [[ -n $proxy ]]; then
  export http_proxy=$proxy https_proxy=$proxy
  apt_options+=(-o "Acquire::http::Proxy=$proxy" -o "Acquire::https::Proxy=$proxy")
fi
apt-get "${apt_options[@]}" update --error-on=any
apt-get "${apt_options[@]}" install -y containerd ca-certificates curl gpg
install -d -m 0755 /etc/containerd /etc/apt/keyrings
runtime_config=$(mktemp)
key=$(mktemp)
trap 'rm -f "$runtime_config" "$key"' EXIT
containerd config default > "$runtime_config"
sed -i 's/SystemdCgroup = false/SystemdCgroup = true/' "$runtime_config"
grep -q 'SystemdCgroup = true' "$runtime_config"
install -m 0644 "$runtime_config" /etc/containerd/config.toml
if [[ -n $proxy ]]; then
  install -d -m 0755 /etc/systemd/system/containerd.service.d
  printf '[Service]\nEnvironment="HTTP_PROXY=%s" "HTTPS_PROXY=%s" "NO_PROXY=localhost,127.0.0.1"\n' "$proxy" "$proxy" \
    > /etc/systemd/system/containerd.service.d/20-kube-trainer-proxy.conf
  systemctl daemon-reload
fi
systemctl enable containerd
systemctl restart containerd

repo=https://pkgs.k8s.io/core:/stable:/v${version%.*}/deb
curl --fail --silent --show-error --location --retry 2 --connect-timeout 10 --max-time 45 "$repo/Release.key" \
  | gpg --batch --yes --dearmor -o "$key"
install -m 0644 "$key" /etc/apt/keyrings/kubernetes-apt-keyring.gpg
printf 'deb [signed-by=/etc/apt/keyrings/kubernetes-apt-keyring.gpg] %s/ /\n' "$repo" \
  > /etc/apt/sources.list.d/kubernetes.list
apt-get "${apt_options[@]}" update --error-on=any
apt-get "${apt_options[@]}" install -y \
  "kubelet=$version-1.1" "kubeadm=$version-1.1" "kubectl=$version-1.1"
apt-mark hold kubelet kubeadm kubectl
systemctl enable kubelet
kubeadm version -o short
