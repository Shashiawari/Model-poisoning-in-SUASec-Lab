packer {
  required_plugins {
    qemu = {
      source  = "github.com/hashicorp/qemu"
      version = "= 1.1.8"
    }
  }
}

variable "image" { type = string }
variable "checksum" { type = string }
variable "work" { type = string }
variable "student_key" { type = string }

source "qemu" "unidesk" {
  iso_url              = var.image
  iso_checksum         = "sha512:${var.checksum}"
  disk_image           = true
  disk_size            = "20G"
  format               = "qcow2"
  accelerator          = "kvm"
  cpus                 = 1
  memory               = 4096
  headless             = true
  disk_interface       = "virtio"
  net_device           = "virtio-net"
  cd_files             = ["${var.work}/seed/user-data", "${var.work}/seed/meta-data"]
  cd_label             = "cidata"
  ssh_username         = "builder"
  ssh_private_key_file = "${var.work}/keys/builder"
  ssh_timeout          = "20m"
  shutdown_command     = "sudo -n shutdown -P now"
  output_directory     = "${var.work}/output"
  vm_name              = "unidesk.qcow2"
}

build {
  sources = ["source.qemu.unidesk"]

  # Wait for the vm to start and prepare the upload folder
  provisioner "shell" {
    inline = ["sudo -n cloud-init status --wait", "mkdir -p /tmp/unidesk-source"]
  }

  # Application files are prepared by build.sh
  provisioner "file" {
    source      = "${var.work}/source/"
    destination = "/tmp/unidesk-source"
  }

  # ssh public key for lab student account
  provisioner "file" {
    source      = var.student_key
    destination = "/tmp/student.pub"
  }

  # run the setup scripts in order
  provisioner "shell" {
    environment_vars = ["DEBIAN_FRONTEND=noninteractive"]
    execute_command  = "sudo -n env {{ .Vars }} {{ .Path }}"
    scripts = [
      # install packages and make the lab users,console auto-login + SSH
      "scripts/system.sh",


      # copy in the app and start it
      "scripts/application.sh",

      # check if student can't read the answers/flags
      "scripts/verify.sh",

      # create the flags file, set up network, clean up
      "scripts/export.sh",
    ]
  }

  # CTF flag  download
  provisioner "file" {
    direction   = "download"
    source      = "/tmp/ctf-export.json"
    destination = "${var.work}/output/ctf-export.json"
  }

  provisioner "shell" {
    inline = ["rm -f /tmp/ctf-export.json"]
  }
}
