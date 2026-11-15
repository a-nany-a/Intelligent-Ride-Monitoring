# Headless Systemd Service Deployment

This guide explains how to install and manage the data collection service on the Raspberry Pi so that it can run headlessly during vehicle road tests without needing an active SSH or VNC connection.

## 1. Configure the Service File

1. Copy the example service unit file:

```bash
cp Code/Deployment/sensor-collector.service.example sensor-collector.service
```

2. Open `sensor-collector.service` in a text editor:

- Replace `User=esw` with your actual Pi username (e.g., `pi` or your custom username).
- Verify the `WorkingDirectory` matches your repository location (`/home/<user>/esw-m26-46_technomagic`).
- Set your desired ride duration in `ExecStart` (e.g., `--duration 300` for 5 minutes).

---

## 2. Install and Enable the Service

Copy the unit file to systemd and reload the daemon:

```bash
# Copy to systemd directory
sudo cp sensor-collector.service /etc/systemd/system/

# Reload systemd manager configuration
sudo systemctl daemon-reload

# Enable service to start on boot (optional, only if you want it to trigger upon power-on)
sudo systemctl enable sensor-collector.service
```

---

## 3. Managing the Collection Service

- **Start Recording Manually**:

```bash
sudo systemctl start sensor-collector.service
```

- **Check Live Health & Status**:

```bash
# Check service status:
sudo systemctl status sensor-collector.service

# View live logging state:
cat current_status.json
```

- **Stop Recording Safely (Before unplugging power)**:

```bash
sudo systemctl stop sensor-collector.service
```
> [!CAUTION]
> Always allow `sensor_logger.py` to stop cleanly via `systemctl stop` or wait for the duration timeout so file buffers and video containers are flushed to disk before disconnecting the power bank.