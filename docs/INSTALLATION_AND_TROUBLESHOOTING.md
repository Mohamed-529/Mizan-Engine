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
