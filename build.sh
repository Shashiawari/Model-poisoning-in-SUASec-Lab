set -euo pipefail
umask 077

# stop the build.
die() { echo "$1"; exit 1; }

source_dir=$(cd "$(dirname "$0")" && pwd)



# if there are 8 inputs then its to build whole network so run that script instead
if (( $# == 8 )); then
    exec bash "$source_dir/build-individual-hacking-machines.sh" "$@"
fi

cd "$source_dir"
workdir=$(realpath -m "${UNIDESK_BUILD_DIR:-$PWD/build}")



[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || die 'run this on a 64-bit Linux machine.'
source /etc/os-release
[[ $ID == debian && $VERSION_ID == 13 ]] || die 'run this on Debian 13.'
[[ $# -le 1 ]] || die 'Run "bash build.sh" with no arguments, or one student key file.'

# all of these tools must be installed.
for tool in packer qemu-system-x86_64 qemu-img xorriso python3 ssh-keygen; do
    command -v "$tool" >/dev/null || die "install this first: $tool"
done

[[ -r /dev/kvm && -w /dev/kvm ]] || die 'cannot use KVM turn on virtualization (/dev/kvm).'
[[ ! -e "$workdir/output" ]] || die 'an old Build exists delete the build/output folder first.'

#keys ssh
mkdir -p "$workdir/keys"
for key in builder student; do
    if [[ $key == student && $# == 1 ]]; then continue; fi
    if [[ ! -f "$workdir/keys/$key" ]]; then
        ssh-keygen -q -t ed25519 -N '' -f "$workdir/keys/$key"
    fi
    ssh-keygen -y -f "$workdir/keys/$key" > "$workdir/keys/$key.pub"
done
student_key=$(realpath "${1:-$workdir/keys/student.pub}")
ssh-keygen -lf "$student_key" >/dev/null


python3 - "$PWD" "$student_key" "$workdir" <<'PY'
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import urllib.request

root = Path(sys.argv[1])
work = Path(sys.argv[3])
base = 'https://cloud.debian.org/images/cloud/trixie/latest/'
name = 'debian-13-generic-amd64.qcow2'

def digest(path, algorithm):
    value = hashlib.new(algorithm)
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()

lock = work / 'image-lock.json'
if lock.exists():
    expected = json.loads(lock.read_text())['sha512']
else:
    with urllib.request.urlopen(base + 'SHA512SUMS', timeout=60) as response:
        lines = response.read().decode('ascii').splitlines()
    expected = next(line.split()[0] for line in lines if len(line.split()) == 2 and line.split()[1].lstrip('*') == name)
if not re.fullmatch('[0-9a-f]{128}', expected):
    raise ValueError('Invalid image checksum')
image = work / name
if not image.exists():
    print('Downloading Debian 13...', flush=True)
    part = work / (name + '.part')
    try:
        with urllib.request.urlopen(base + name, timeout=60) as response, part.open('wb') as output:
            shutil.copyfileobj(response, output)
        if digest(part, 'sha512') != expected:
            raise ValueError('Debian download differs from the expected checksum. Preserve or review the image lock before changing versions.')
        part.replace(image)
    finally:
        part.unlink(missing_ok=True)
elif digest(image, 'sha512') != expected:
    raise ValueError('Cached Debian image checksum failed')
lock.write_text(json.dumps({'url': base + name, 'sha512': expected}, indent=2))
payload = work / 'source'
payload.mkdir(exist_ok=True)
shutil.copy2(root / 'start.py', payload / 'start.py')
for directory in ('model', 'unidesk', 'modified model'):
    for path in (root / directory).rglob('*'):
        if not path.is_file() or '__pycache__' in path.parts:
            continue
        if path.suffix not in ('.py', '.csv', '.json', '.html', '.js', '.css'):
            continue
        if path == root / 'model/model.json':
            continue
        target = payload / path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
seed = work / 'seed'
seed.mkdir(exist_ok=True)
public = (work / 'keys/builder.pub').read_text().strip()
(seed / 'user-data').write_text('#cloud-config\n' + json.dumps({
    'hostname': 'unidesk', 'manage_etc_hosts': True, 'disable_root': True, 'ssh_pwauth': False,
    'users': [{'name': 'builder', 'shell': '/bin/bash', 'lock_passwd': True,
               'sudo': ['ALL=(ALL) NOPASSWD:ALL'], 'ssh_authorized_keys': [public]}]
}))
(seed / 'meta-data').write_text(json.dumps({'instance-id': 'unidesk-' + hashlib.sha256(public.encode()).hexdigest()[:16], 'local-hostname': 'unidesk'}))
(work / 'variables.pkrvars.json').write_text(json.dumps({
    'image': str(image), 'checksum': expected, 'work': str(work), 'student_key': sys.argv[2]
}))
print('Debian verified; application and build configuration prepared.', flush=True)
PY

#packer
packer init "$source_dir/unidesk.pkr.hcl"
packer validate -var-file="$workdir/variables.pkrvars.json" "$source_dir/unidesk.pkr.hcl"
packer build -var-file="$workdir/variables.pkrvars.json" "$source_dir/unidesk.pkr.hcl"


echo "VM ready: $workdir/output/unidesk.qcow2"
chmod 600 "$workdir/output/ctf-export.json"
echo "SUASecLab flags: $workdir/output/ctf-export.json (keep private)"
echo 'Deploy only on the assigned isolated laboratory network.'
echo 'Application: http://VM_IP:8001; login: alice / StudentLab!23'
echo 'Student exercises: run unidesk-lab list as labstudent'
echo 'Student Linux account: labstudent; training files: /var/lib/unidesk/training'
echo "VM administration key: $workdir/keys/builder (keep private)"
if [[ $# == 0 ]]; then echo "Student SSH key: $workdir/keys/student"; fi
