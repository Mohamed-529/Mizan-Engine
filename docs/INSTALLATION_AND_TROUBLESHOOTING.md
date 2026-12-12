# ChronoGuard — Installation & Troubleshooting Guide

## 1. Supported Host & Target Environments

- **Host OS:** Linux (Ubuntu 22.04 / 24.04 LTS) or Windows 11 with WSL2 (Ubuntu 24.04 LTS)
- **QNX SDK:** QNX Software Development Platform (SDP) 8.0 (`qcc`, `traceprinter`, `mkqnximage`)
- **QNX Target:**
  - QNX 8.0 x86_64 virtual target under QEMU/KVM (`procnto-smp-instr`), **or**
  - Physical QNX 8.0 hardware (e.g., Raspberry Pi 4 / x86_64 target) reachable via SSH with `procnto-smp-instr` and `tracelogger`.
- **Host Runtime:** Python 3.10+ (standard library only — zero external `pip` runtime dependencies), Node.js 18+ (only for building the optional React dashboard).

---

## 2. Step-by-Step Setup (Windows 11 + WSL2 + QNX SDP 8.0 + QEMU/KVM)

### Step 1: Provision WSL2 Ubuntu 24.04 & QEMU
```powershell
wsl --install -d Ubuntu-24.04
```
Inside WSL2 Ubuntu:
```bash
sudo apt-get update && sudo apt-get install -y \
  qemu-system-x86 qemu-utils openssh-client python3 python3-venv make git
```
Verify hardware KVM acceleration:
```bash
ls -la /dev/kvm
```

### Step 2: Install QNX SDP 8.0
1. Acquire a free non-commercial QNX Everywhere SDP 8.0 license at `https://www.qnx.com/products/everywhere/` and deploy it to your email in myQNX License Manager.
2. Download the Linux QNX Software Center installer (`qnx-setup-*-linux.run`).
3. Extract and install SDP 8.0 into `/opt/qnx/qnx800`:
   ```bash
   chmod +x qnx-setup-*.run
   ./qnx-setup-*.run force-override disable-auto-start agree-to-license-terms /opt/qnx
   /opt/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt -addLicenseKey "<YOUR_KEY>"
   /opt/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt -myqnx.user "<EMAIL>" -myqnx.password "<PASS>" -mirrorBaseline qnx800
   /opt/qnx/qnxsoftwarecenter/qnxsoftwarecenter_clt -myqnx.user "<EMAIL>" -myqnx.password "<PASS>" -installBaseline com.qnx.qnx800 -destination /opt/qnx/qnx800 -cleanInstall
   ```

### Step 3: Build & Boot Instrumented QNX 8.0 QEMU Target
```bash
source /opt/qnx/qnx800/qnxsdp-env.sh
ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_qnx
mkdir -p ~/qnx-vm && cd ~/qnx-vm
mkqnximage --noprompt --type=qemu --arch=x86_64 --proc=procnto-smp-instr \
  --cpu=2 --ram=1G --graphics=no --ssh-ident=~/.ssh/id_qnx.pub --build

qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 1G \
  -hda ~/qnx-vm/output/disk-qemu \
  -netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 \
  -device virtio-net-pci,netdev=net0 \
  -nographic -serial file:~/qnx-vm/serial.log -monitor none &
```

### Step 4: Install & Run ChronoGuard
```bash
source /opt/qnx/qnx800/qnxsdp-env.sh
make -C target
make -C examples/external_app
python3 -m pip install --no-build-isolation --no-deps -e .
chronoguard health
chronoguard suite --contract chronoguard.example.json
```

### Step 5: Build & Launch Dashboard
```bash
cd dashboard && npm install && npm run build && cd ..
chronoguard serve --bind 0.0.0.0 --listen-port 8080
```

---

## 3. Troubleshooting Real-World QNX 8.0 Issues

| Symptom | Root Cause | Fix |
|---|---|---|
| `qnxsoftwarecenter_clt` returns `Unknown argument: -myqnx` in PowerShell | PowerShell 5.1 splits unquoted `-myqnx.user` at the dot | Run via a Linux bash script inside WSL2 |
| `qnxsoftwarecenter_clt` returns `Authentication failed` when password read via PowerShell→WSL | Windows stdin appends `\r` to `read -s` | Strip CR: `QNX_PASS="${QNX_PASS%$'\r'}"` |
| `Error: Cannot find anything in local repository` | Metadata cache not mirrored yet | Run `-mirrorBaseline qnx800` before `-installBaseline com.qnx.qnx800` |
| `tracelogger` fails or captures 0 events | Standard non-instrumented kernel (`procnto-smp`) booted | Rebuild image with `--proc=procnto-smp-instr` |
| QEMU guest has no network / SSH refuses connection | Wrong virtual NIC model | QNX 8.0 `start_net.sh` uses `vtnet_pci`; pass `-device virtio-net-pci,netdev=net0` |
| Gate returns `INCONCLUSIVE` (exit code `2`) | High host/VM background load (`CV > 0.35`) or dropped trace buffers | Close heavy host apps, ensure `/dev/kvm` is active, increase `--runs` |
