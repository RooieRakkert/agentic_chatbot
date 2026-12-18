# Docker Desktop stops answering (local development on Windows)

**Symptom:** `docker ps`, `docker version` or `docker compose` hang without output, while the
containers keep running (the API on port 8000 still answers).

**What it is not:** memory. On 2026-12-17 the VM had 15.5 GB, the kernel log showed no
out-of-memory kill, and about 5.7 GB was still available with the LLM loaded.

**What the logs show:** each time, shortly after an image build, Docker Desktop's
`%LOCALAPPDATA%\Docker\log\vm\init.log` reports
`session healthcheck failed fatally: ... only one connection allowed` (the build session
between the CLI and BuildKit). From then on the Windows-side engine proxy stops answering;
`dockerd` and `containerd` inside the VM are still alive. It happened with `docker compose up
--build` and with plain `docker build` (the build itself finished).

**Recover:**
1. Quit Docker Desktop from the tray icon. If that hangs, stop the `Docker Desktop` and
   `com.docker.backend` processes in Task Manager.
2. `wsl --terminate docker-desktop`, then start Docker Desktop again.
3. If an error dialog appears, choose restart or quit. **Never "Reset to factory defaults"**:
   it deletes the database volume.
4. `docker compose up -d` (data volumes survive a restart).

**Avoid:** build images when you need them, then restart Docker Desktop before long work; keep
Docker Desktop updated (4.103 was waiting to install on 2026-12-17), since the error is in its
build-session proxy, not in this project.

**Also seen (2026-12-17):** a long `docker compose exec` (a 10-minute eval) ended with "500
Internal Server Error ... /exec/<id>/json" and the engine then stopped answering. Release with
`scripts/release.py --kp-on-host` to avoid long execs.
