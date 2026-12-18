#!/bin/bash
# packages and lab accounts, console autologin and SSH policy.
set -euo pipefail
source /etc/os-release
[[ $ID == debian && $VERSION_ID == 13 && $EUID == 0 ]]
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y python3 openssh-server sqlite3
groupadd --system unidesk
groupadd unidesk-trainees
useradd --system --gid unidesk --groups unidesk-trainees --home-dir /var/lib/unidesk --shell /usr/sbin/nologin unidesk
useradd --create-home --shell /bin/bash --groups unidesk-trainees labstudent
usermod -p '*' labstudent
install -d -m 755 /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/student.conf <<'GETTY'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin labstudent --noclear %I linux
GETTY
systemctl enable getty@tty1.service
cat >> /home/labstudent/.profile <<'PROFILE'

if [ "$(tty)" = /dev/tty1 ]; then
    printf '\nUniDesk student exercises\nRun: unidesk-lab list\nEnter the password for your UniDesk web account when prompted.\n\n'
fi
PROFILE
install -d -o labstudent -g labstudent -m 700 /home/labstudent/.ssh
install -o labstudent -g labstudent -m 600 /tmp/student.pub /home/labstudent/.ssh/authorized_keys
install -d -m 755 /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/60-unidesk.conf <<'SSH'
Match User labstudent
    AuthenticationMethods publickey
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    AllowTcpForwarding no
    X11Forwarding no
Match all
SSH
