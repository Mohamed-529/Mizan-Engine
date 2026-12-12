# ChronoGuard — Physical QNX 8.0 Hardware Readiness & Deployment Checklist

## 1. Local Hardware Audit (2026-12-13)

- **Connected Serial / USB Boards:** Only `Intel(R) Active Management Technology - SOL (COM3)` — no physical Raspberry Pi 4, JTAG, or external QNX hardware attached.
- **Authorized Remote Physical QNX Targets:** None configured or accessible.
- **Host PC Compatibility:** Windows 11 Pro x86_64 host (single machine — cannot non-destructively overwrite disk to dual-boot bare-metal QNX without explicit hardware allocation).
- **Verified Cross-Compilation:** `qcc -Vgcc_ntoaarch64le -O2` compiled `cg_workload` & `cg_interferer` cleanly (`ELF 64-bit LSB pie executable, ARM aarch64, interpreter /usr/lib/ldqnx-64.so.2`).

---

## 2. Officially Supported QNX 8.0 Physical Hardware Targets

| Board / Target | Architecture | Official QNX 8.0 Package / BSP | Licensing | Recommended For |
|---|---|---|---|---|
| **Raspberry Pi 4 Model B** (Rev 1.2 / 1.4 / 1.5, 4 GB or 8 GB RAM) | `aarch64le` | `com.qnx.qnx800.quickstart.rpi4` (Quick Start Target Image) or `BSP_raspberrypi-bcm2711-rpi4_br-800` | Free non-commercial QNX Everywhere SDP 8.0 | Lowest-cost physical HIL target (`~$55–$75`) |
| **Generic x86_64 Industrial PC / Intel NUC** (UEFI + Intel `igc`/`e1000` NIC) | `x86_64` | `mkqnximage --type=usb --arch=x86_64 --proc=procnto-smp-instr` | Free non-commercial QNX Everywhere SDP 8.0 | Native x86_64 bare-metal WCET benchmarking |

---

## 3. Step-by-Step Physical Raspberry Pi 4 Deployment Checklist

1. **Acquire Board & Boot Media:** Raspberry Pi 4 Model B (4 GB+), microSD card (16 GB+ Class 10), Ethernet cable, optional USB-to-UART serial cable (3.3 V, 115200 8N1).
2. **Install QNX 8.0 RPi4 Quick Start Target Image via QSC:**
   ```bash
   qnxsoftwarecenter_clt -installPackage com.qnx.qnx800.quickstart.rpi4 -destination /opt/qnx/qnx800
   ```
3. **Prepare Bootable microSD Image (Instrumented Kernel):**
   - Flash the unpacked QNX 8.0 RPi4 image (`qnx-rpi4.img`) to the microSD card (verify `procnto-smp-instr` is selected in the IFS buildfile so `/system/bin/tracelogger -w` is active).
4. **Boot & Verify SSH Connectivity:**
   ```bash
   # On RPi4 console:
   ifconfig genet0
   sshd
   # From host:
   ssh-copy-id -i ~/.ssh/id_qnx.pub root@<RPI4_IP>
   ssh -i ~/.ssh/id_qnx root@<RPI4_IP> "uname -a && pidin info && which tracelogger"
   ```
5. **Cross-Compile ChronoGuard Target Suite for ARM64 (`aarch64le`):**
   ```bash
   source /opt/qnx/qnx800/qnxsdp-env.sh
   make -C target ARCH=gcc_ntoaarch64le
   ```
6. **Execute Physical Hardware Benchmark & Release Gate:**
   ```bash
   chronoguard --host <RPI4_IP> --port 22 --user root --ssh-key ~/.ssh/id_qnx health
   chronoguard --host <RPI4_IP> --port 22 check \
     --contract chronoguard.example.json \
     --baseline-binary target/build/gcc_ntoaarch64le/cg_workload \
     --candidate-binary target/build/gcc_ntoaarch64le/cg_workload \
     --baseline-args "--mode baseline --iterations 100 --warmup 15" \
     --candidate-args "--mode transitive_pi --iterations 100 --warmup 15"
   ```

---

## 4. Honest Status Boundary

- **ARM64 Compilation:** **VERIFIED** (`target/build/gcc_ntoaarch64le/cg_workload`, `cg_interferer`).
- **Physical Hardware Execution:** **EXTERNAL HARDWARE BLOCKER** (no physical QNX 8.0 board currently attached; zero physical hardware WCET guarantees claimed from QEMU/KVM runs).
