#!/bin/bash
set -euo pipefail
install -d -o root -g unidesk -m 750 /opt/unidesk
cp -R /tmp/unidesk-source/. /opt/unidesk/
chown -R root:unidesk /opt/unidesk
find /opt/unidesk -type d -exec chmod 750 {} +
find /opt/unidesk -type f -exec chmod 640 {} +
install -o root -g unidesk-trainees -m 750 /opt/unidesk/unidesk/student_check.py /usr/local/bin/unidesk-lab
install -d -o root -g unidesk-trainees -m 750 "/home/labstudent/modified model"
install -o root -g unidesk-trainees -m 640 "/opt/unidesk/modified model/replacement.json" "/home/labstudent/modified model/replacement.json"
install -d -o unidesk -g unidesk -m 755 /var/lib/unidesk
cd /opt/unidesk
runuser -u unidesk -- python3 -B -c "from unidesk.filesystem import FilesystemLab; FilesystemLab('/var/lib/unidesk/private', '/var/lib/unidesk/training').initialize()" >/dev/null
chown -R unidesk:unidesk-trainees /var/lib/unidesk/training
cat > /usr/local/sbin/unidesk-reset <<'RESET'
#!/bin/bash
set -euo pipefail
umask 077
[[ $EUID == 0 ]] || { echo 'Root access required'; exit 1; }
[[ $# -eq 0 ]] || { echo 'Usage: unidesk-reset'; exit 1; }
systemctl stop unidesk.service
find /var/lib/unidesk/training/model-inbox -mindepth 1 -delete
runuser -u unidesk -- python3 -B /opt/unidesk/start.py --data-dir /var/lib/unidesk --reset --confirm-reset
systemctl start unidesk.service
RESET
chmod 755 /usr/local/sbin/unidesk-reset
cat > /etc/systemd/system/unidesk.service <<'SERVICE'
[Unit]
Description=UniDesk
After=network.target
[Service]
User=unidesk
Group=unidesk
WorkingDirectory=/opt/unidesk
ExecStart=/usr/bin/python3 -B /opt/unidesk/start.py --data-dir /var/lib/unidesk --host 0.0.0.0 --allow-lan
Restart=on-failure
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/unidesk
MemoryMax=1G
[Install]
WantedBy=multi-user.target
SERVICE
sshd -t
systemctl daemon-reload
systemctl enable --now ssh unidesk.service
systemctl reload ssh
