#!/bin/bash
#flggs
set -euo pipefail
cd /opt/unidesk
python3 -B -m unidesk.export_flags --new-instance
install -o builder -g builder -m 600 /var/lib/unidesk/private/private/ctf-export.json /tmp/ctf-export.json
rm -f /etc/netplan/50-cloud-init.yaml
cat > /etc/netplan/60-unidesk.yaml <<'NETWORK'
network:
  version: 2
  ethernets:
    lab:
      match:
        name: "e*"
      dhcp4: true
      dhcp6: true
      dhcp-identifier: mac
NETWORK
chmod 600 /etc/netplan/60-unidesk.yaml
netplan generate
touch /etc/cloud/cloud-init.disabled
python3 -c "import shutil; shutil.rmtree('/tmp/unidesk-source')"
rm -f /tmp/student.pub
