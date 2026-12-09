#!/bin/bash
# ship.sh -- on forms1, as root (sudo, from the user who has the ssh key of the nodes, e.g. chris): ee-api built
# (./mvnw as the owner of the repo), its image (api/Dockerfile, Docker) taken to the containerd of every node of k3s
# (no registry: ssh, k3s ctr images import), and the files of k3s/ to the first node; then the command to run there.
# lab_update (bank/k8s/lab_update.sh) runs it and then deploy.sh. docs/ODIGIES.md §2γ.
#
#   sudo ./k3s/ship.sh                       the nodes 192.168.178.211 .212 .213
#   sudo ./k3s/ship.sh --link                and the links (link.properties and link.key of /etc/ee-api)
#   sudo ./k3s/ship.sh --no-build 192.168.182.211
#
# The tag: the commit (git rev-parse --short HEAD): every version its own, a rollout to it and back.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
LINK_FILE=${EE_LINK_FILE:-/etc/ee-api/link.properties}
LINK_KEY=${EE_LINK_KEY:-/etc/ee-api/link.key}
BUILD=1
LINK=
NODES=()
for a in "$@"; do
  case $a in
    --no-build) BUILD= ;;
    --link) LINK=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) NODES+=("$a") ;;
  esac
done
[ ${#NODES[@]} -gt 0 ] || NODES=(192.168.178.211 192.168.178.212 192.168.178.213)
die() { echo "== $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "as root: sudo $0 $*"
U=${SUDO_USER:-root}
OWNER=$(stat -c %U "$ROOT")
TAG=$(runuser -u "$OWNER" -- git -C "$ROOT" rev-parse --short HEAD)
IMAGE=localhost/ee/ee-api:$TAG
command -v docker >/dev/null || die "no Docker on this machine"
ssh_n() { runuser -u "$U" -- ssh -o BatchMode=yes -o ConnectTimeout=10 "$@"; }

if [ -n "$BUILD" ]; then
  echo "== the jar (as $OWNER; the first time Maven downloads: some minutes)"
  runuser -u "$OWNER" -- bash -c "cd '$ROOT/api' && ./mvnw -q -B -DskipTests package"
  echo "== the image $IMAGE"
  docker build -q -f "$ROOT/api/Dockerfile" -t "$IMAGE" "$ROOT/api" >/dev/null
fi
docker image inspect "$IMAGE" >/dev/null 2>&1 || die "no image $IMAGE (without --no-build)"
TAR=$(mktemp /tmp/ee-api-XXXXXX.tar)
trap 'rm -f "$TAR"' EXIT
docker save -o "$TAR" "$IMAGE"
for n in "${NODES[@]}"; do
  echo "== to $n"
  ssh_n "$n" 'sudo -n /usr/local/bin/k3s ctr images import -' < "$TAR" >/dev/null
done

N1=${NODES[0]}
echo "== k3s/ to $N1:ee-k3s/"
ssh_n "$N1" 'mkdir -p ee-k3s'
for f in ee-api.yaml deploy.sh; do ssh_n "$N1" "cat > ee-k3s/$f" < "$HERE/$f"; done
ssh_n "$N1" 'chmod +x ee-k3s/deploy.sh'
if [ -n "$LINK" ]; then
  [ -f "$LINK_FILE" ] || die "no $LINK_FILE (EE_LINK_FILE=<the file of the links>)"
  echo "== the links to $N1:ee-k3s/link.properties (deploy.sh makes it a Secret and deletes it)"
  ssh_n "$N1" 'umask 077 && cat > ee-k3s/link.properties' < "$LINK_FILE"
  if grep -q '=enc:' "$LINK_FILE"; then                # sealed: its key too
    [ -f "$LINK_KEY" ] || die "link.properties is sealed but no $LINK_KEY (EE_LINK_KEY=<its key>)"
    ssh_n "$N1" 'umask 077 && cat > ee-k3s/link.key' < "$LINK_KEY"
  fi
fi
echo "== now on $N1:  sudo ~/ee-k3s/deploy.sh $TAG"
