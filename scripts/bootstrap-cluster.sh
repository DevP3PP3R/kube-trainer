#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
# Multipass exec forwards stdin. The two commands that need it reopen it below.
exec </dev/null

version=1.37.4
state=${KUBE_TRAINER_HOME:-"$PWD/.trainer"}
proxy=${KUBE_TRAINER_PROXY:-}
if [[ -n $proxy && ! $proxy =~ ^http://[a-zA-Z0-9.-]+:[0-9]+$ ]]; then
  echo "KUBE_TRAINER_PROXY must be a credential-free http://host:port URL" >&2
  exit 2
fi
flannel=https://github.com/flannel-io/flannel/releases/download/v0.29.0/kube-flannel.yml
flannel_sha=7d26cd507c544cadf9efc2f13f48e9820bc2e593cdd0ea3149f3649c50799b5e
socket=unix:///run/containerd/containerd.sock
mkdir -p "$state"

# Launch missing instances only. Keep the template VM outside the cluster.
for node in cka-control cka-worker; do
  if ! multipass info "$node" >/dev/null 2>&1; then
    multipass launch 24.04 --name "$node" --cpus 2 --memory 3G --disk 25G
  fi
  multipass start "$node"
  multipass exec "$node" -- cloud-init status --wait
done

for node in cka-control cka-worker; do
  multipass exec "$node" -- sudo bash -s -- "$version" "$proxy" < scripts/prepare-node.sh &
  if [[ $node == cka-control ]]; then control_pid=$!; else worker_pid=$!; fi
done
prepare_status=0
wait "$control_pid" || prepare_status=1
wait "$worker_pid" || prepare_status=1
(( prepare_status == 0 )) || exit "$prepare_status"

control() { multipass exec cka-control -- sudo "$@"; }
kube() { control kubectl --kubeconfig=/etc/kubernetes/admin.conf "$@"; }
ip=$(multipass exec cka-control -- hostname -I | awk '{print $1}')
[[ $ip =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]

if control test -s /etc/kubernetes/admin.conf; then
  # Recognize a previous bootstrap, including clusters created before the local marker.
  if ! control test -f /var/lib/kube-trainer/control-plane; then
    owner=$(kube --request-timeout=15s -n kube-system get configmap kube-trainer-cluster \
      --ignore-not-found -o jsonpath='{.data.owner}')
    if [[ $owner != kube-trainer ]]; then
      echo "Existing control plane has no kube-trainer ownership marker; stopping." >&2
      exit 1
    fi
  fi
else
  control install -d -m 0700 /var/lib/kube-trainer
  control touch /var/lib/kube-trainer/control-plane
  # Avoid exposing the bootstrap join credential in the host output.
  control kubeadm init --skip-token-print --token-ttl 1m \
    --kubernetes-version "v$version" --apiserver-advertise-address "$ip" \
    --pod-network-cidr 10.244.0.0/16 --cri-socket "$socket"
fi
kube --request-timeout=15s get namespace kube-system -o name
control bash -o pipefail -c '
  set -e
  manifest=$(mktemp)
  trap "rm -f \"\$manifest\"" EXIT
  https_proxy="$1" curl -fsSL --retry 2 --connect-timeout 10 --max-time 90 "$2" -o "$manifest"
  if ! printf "%s  %s\n" "$3" "$manifest" | sha256sum --check --status; then
    echo "Flannel manifest checksum mismatch" >&2
    exit 1
  fi
  kubectl --kubeconfig=/etc/kubernetes/admin.conf --request-timeout=30s apply -f "$manifest"
' _ "$proxy" "$flannel" "$flannel_sha"
if [[ -z $(kube get node cka-worker --ignore-not-found -o name) ]]; then
  # Transfer the short-lived token over stdin and revoke it after the join.
  ca_hash=$(control cat /etc/kubernetes/pki/ca.crt | openssl x509 -pubkey -noout \
    | openssl pkey -pubin -outform der | openssl dgst -sha256 -r | awk '{print $1}')
  token=$(control kubeadm token create --ttl 15m)
  join_status=0
  printf '%s\n' "$token" | multipass exec cka-worker -- sudo bash -c \
    'IFS= read -r token; kubeadm join "$1:6443" --token "$token" --discovery-token-ca-cert-hash "sha256:$2" --cri-socket "$3"' \
    _ "$ip" "$ca_hash" "$socket" || join_status=$?
  control kubeadm token delete "${token%%.*}"
  (( join_status == 0 )) || exit "$join_status"
fi

kube wait --for=condition=Ready node/cka-control node/cka-worker --timeout=300s
kube -n kube-system rollout status deployment/coredns --timeout=180s
kube -n kube-system create configmap kube-trainer-cluster --from-literal=owner=kube-trainer \
  --dry-run=client -o yaml | kube apply -f -
# Install a standalone config without touching the default kubectl context.
config_tmp=$(mktemp "$state/.kubeconfig.XXXXXX")
trap 'rm -f "$config_tmp"' EXIT
# Keep the Multipass stdout a pipe on macOS. It can stall on file redirects.
control cat /etc/kubernetes/admin.conf | cat > "$config_tmp"
mv "$config_tmp" "$state/admin.kubeconfig"
kube get nodes -o wide
