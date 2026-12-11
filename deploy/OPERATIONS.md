# Deployment and operations

## Delivery model

- **Automated CI** is the existing GitHub Actions workflow (`.github/workflows/ci.yml`): every push/PR runs backend, frontend, and connected integration checks.
- **Manually triggered continuous delivery** is `bash deploy/deploy.sh --deploy`, run by an operator over the existing SSH access. It fetches `origin/main` and requires a successful CI run for that exact commit through GitHub's public Actions API.
- **Fully automatic continuous deployment** would deploy every passing main commit without an operator starting the release. This project does not do that. Azure OIDC is unavailable, and no runner or new SSH access is introduced.

## Architecture and decisions

The Ubuntu host runs Docker Compose for PostgreSQL/pgvector, Redis, API, Celery worker, and beat. Nginx is host installed, serves `/var/www/analyst-releases/current`, proxies `/api/` to loopback port 8000, and terminates HTTPS. Deploy builds the CPU-only locked Python image with Docker BuildKit cache and builds the frontend with Node/npm before changing running services. It runs forward Alembic migrations, then recreates only API, worker, and beat. It never invokes `down`, `down -v`, or changes named volumes. PostgreSQL backup files and release artifacts live outside the checkout under `~/deployment-backups/` with private permissions.

The deploy lock uses `flock`; tracked worktree changes stop deployment before any reset. Successful CI is required for the exact fetched commit. The GitHub API must be reachable and return a successful run for `.github/workflows/ci.yml`; API errors and missing runs fail closed. The API endpoint checked publicly is `/api/health/ready` (Nginx strips `/api/` before proxying).

The VM needs Bash, Git, Docker with Compose plugin, curl, jq, df, flock, sha256sum, and Node.js/npm. Backup archive validation uses the matching PostgreSQL `pg_restore` utility inside the database container; no host PostgreSQL client is required for routine backups. Ensure the deployment account can use Docker, write the configured frontend root and its parent directory for staging and directory replacement, and read the production `.env`; keep `.env` mode 600. `frontend/.env.production` is a public build-time config and must not contain secrets.

## First-time setup and preflight

Copy these tracked scripts/docs with the application checkout; do not copy `.env` from a workstation. On the VM, install prerequisites from trusted Ubuntu repositories, check out the project in its established deployment directory, and keep the live `.env` there. Inspect `docker-compose.prod.yml`, `frontend/.env.production`, host Nginx root and public hostname. Run:

```bash
cd ~/projects/agentic-data-analyst
bash deploy/deploy.sh --preflight
```

Preflight validates dependencies/configuration, Docker Compose syntax, lock acquisition, tracked worktree cleanliness, and minimum free space (default 2 GiB). It does not fetch, build, migrate, or restart services. Paths and threshold can be adjusted with `COMPOSE_FILE`, `FRONTEND_ROOT`, `BACKUP_ROOT`, and `MIN_FREE_KB` after verifying the actual host layout.

## Release

Do not run the release until frontend staging permissions have been resolved and backup validation has passed on Azure.

```bash
bash deploy/deploy.sh --deploy
```

The script fetches `origin/main`, verifies the latest CI run for that exact commit, records the last successfully deployed commit (initially the checkout HEAD if no marker exists) and backend image ID, and retains the existing frontend build at cutover. It makes a custom-format PostgreSQL dump and validates it before building. Backend and frontend builds happen while the old application remains available. Forward migrations are applied with the old API still serving; then the frontend directory is switched and only API, worker, and beat are recreated. Bounded checks cover local backend readiness, Celery ping, public homepage, public HTTPS readiness, and app container states. The last successful commit marker is kept in `~/deployment-backups/current-deployment`.

This is a short rolling gap for API/frontend replacement, not blue/green deployment. On a migration failure the script stops before app cutover and does not restore a database or downgrade. Inspect logs and schema before any manual action. Migrations should be designed to be backward compatible with the currently running version (expand/contract): additive changes first, deploy compatible code, remove obsolete schema only in a later release.

## Application recovery

Find the release folder name:

```bash
ls -1t ~/deployment-backups/releases
```

Review the release's migration files and current database schema. Rollback is allowed only when the prior application is compatible with the current schema. From the deployed checkout, run:

```bash
bash deploy/deploy.sh --rollback --schema-compatible "REPLACE_WITH_RELEASE_FOLDER"
```

The explicit flag is an operator assertion. The procedure retags the saved backend image, recreates only API/worker/beat, and restores the saved frontend directory. It does not roll back Git, restore a database, or downgrade migrations. If compatibility is uncertain, keep the schema and perform a forward fix. A failed migration may have partially committed work; inspect Alembic state and database before proceeding. Recovery artifacts need sufficient disk space and must not be manually pruned before the release window closes.

## PostgreSQL backups

Run a one-off backup:

```bash
bash deploy/backup.sh --once
```

The script runs `pg_dump -Fc` in the database container, streams it to a mode-600 temporary file under `~/deployment-backups/database/`, validates using `pg_restore --list` inside the database container, and renames only a valid archive into place. An interrupted/invalid archive is removed. Default retention is seven days; override with `DEPLOY_BACKUP_RETENTION_DAYS=30`. Deployment uses 30-day retention for its safety snapshot. Retention cleanup only matches this script's `database-*.dump` archives.

### Daily scheduling (cron)

Use the deployment account's crontab (adjust checkout path). Cron has a sparse environment, so use absolute paths and send output to a private log:

```cron
17 2 * * * cd /home/azureuser/projects/agentic-data-analyst && /bin/bash /home/azureuser/projects/agentic-data-analyst/deploy/backup.sh --once >> /home/azureuser/deployment-logs/backup-cron.log 2>&1
```

Create the log directory with mode 700 first. A systemd timer is also suitable: create a oneshot service invoking the script through `/bin/bash` with `WorkingDirectory=/home/azureuser/projects/agentic-data-analyst` and `User=azureuser`, then a timer with `OnCalendar=daily`, `Persistent=true`, and `RandomizedDelaySec=15m`; enable the timer. Confirm scheduling using `systemctl list-timers` and inspect the journal. Do not run both schedulers unintentionally.

### Isolated restore test

Perform restore tests on an isolated disposable PostgreSQL/pgvector instance, never on the production database. Create a fresh test database/container with matching PostgreSQL major version and extensions. Use a PostgreSQL 17 or compatible newer client for the isolated restore and substitute the actual archive timestamp below:

```bash
archive="$HOME/deployment-backups/database/database-REPLACE_WITH_TIMESTAMP.dump"
docker compose -f docker-compose.prod.yml exec -T db \
  pg_restore --list < "$archive"
pg_restore --no-owner --no-privileges --dbname='postgresql://restore_tester@127.0.0.1:55432/restore_test' "$archive"
```

Use credentials via a protected `PGPASSFILE` or prompt, not a command-line password. Check key tables, row counts, extension availability, and application-level reads. Destroy only the isolated test instance after recording the result; never use a production Compose volume for this test.

### Off-server copy

Keep a second encrypted copy outside the VM because a disk backup does not survive VM loss. For example, from a trusted workstation with SSH access, pull a selected archive using `scp` to an encrypted local disk, or push it to an organization-approved encrypted object store with narrowly scoped credentials. Verify the archive checksum (`sha256sum`) at both ends, restrict access, and test recovery periodically. Do not put archives in Git, public storage, or this repository; database contents can include sensitive user data. Off-server transfer and encryption are operator-managed and are not performed by these scripts.

## Monitoring

Run `bash deploy/monitor.sh` manually or schedule it every five minutes. It checks public HTTPS homepage and readiness, local readiness, all required Compose services, Celery ping, disk space, memory/swap readability, and logs container restart counts. Logs are timestamped under `~/deployment-logs/`, mode 700, with 30-day retention by default. A nonzero exit means one or more checks failed. Inspect the timestamped log and `docker compose -f docker-compose.prod.yml logs --tail=100 api worker beat db redis`; alerts are not sent by this script.

For public external checks with email alerts, UptimeRobot currently lists 50 monitors, five-minute checks, and email alerts in its [free monitoring plan](https://uptimerobot.com/free-uptime-monitoring/). Configure an HTTP monitor for `https://agentic-data-analyst.centralindia.cloudapp.azure.com/api/health/ready` and an email contact in its dashboard. This is an external third-party availability signal; do not place credentials in the monitor URL.

Example cron entries (create log directory first):

```cron
*/5 * * * * cd /home/azureuser/projects/agentic-data-analyst && /bin/bash /home/azureuser/projects/agentic-data-analyst/deploy/monitor.sh >> /home/azureuser/deployment-logs/monitor-cron.log 2>&1
17 2 * * * cd /home/azureuser/projects/agentic-data-analyst && /bin/bash /home/azureuser/projects/agentic-data-analyst/deploy/backup.sh --once >> /home/azureuser/deployment-logs/backup-cron.log 2>&1
```

## Security and operations notes

- The scripts never print `.env` values or pass database credentials in host command arguments. Keep SSH private keys outside Git and continue using the existing SSH access controls.
- GitHub Actions API access is anonymous/public and rate limited. This design intentionally fails closed; if the endpoint is unavailable, resolve access/connectivity and retry rather than bypassing verification.
- `git reset --hard` is reached only after tracked changes are rejected and CI is verified; untracked files obstructing tracked paths can be removed by Git. Keep the deployment checkout dedicated to releases.
- No Docker volume deletion, database restore, automatic migration downgrade, self-hosted runner, or additional inbound SSH rule is used.
- Images and release builds consume disk. Check free space and prune only reviewed, unused artifacts; never use `docker system prune --volumes`.
- Neither these docs nor the scripts establish that the production deployment succeeded. The operator must run and inspect them on Azure.

## Windows PowerShell workflow

From the project root on Windows, run the shell checks in WSL (install ShellCheck there if it is not present), then review and stage only the delivery files. Native Windows cannot run these Unix shell checks. Do not stage `.env`, database data, or unrelated workspace edits:

```powershell
wsl bash -n /mnt/c/Users/ameer/projects/agentic-data-analyst/deploy/deploy.sh
wsl bash -n /mnt/c/Users/ameer/projects/agentic-data-analyst/deploy/backup.sh
wsl bash -n /mnt/c/Users/ameer/projects/agentic-data-analyst/deploy/monitor.sh
wsl shellcheck /mnt/c/Users/ameer/projects/agentic-data-analyst/deploy/deploy.sh /mnt/c/Users/ameer/projects/agentic-data-analyst/deploy/backup.sh /mnt/c/Users/ameer/projects/agentic-data-analyst/deploy/monitor.sh
wsl bash -lc 'cd /mnt/c/Users/ameer/projects/agentic-data-analyst && python3 -m unittest discover -s tests -p test_deploy_scripts.py -v'
git status --short
git add deploy/deploy.sh deploy/backup.sh deploy/OPERATIONS.md tests/test_deploy_scripts.py
git diff --cached --check
git commit -m "fix(devops): validate backups using container PostgreSQL utilities"
git push -u origin fix/production-operations
```

Wait for CI on the fix branch, merge into main, and wait for CI on main to pass before updating Azure. Then connect using the already configured SSH alias/key (substitute your existing host alias; no new key/port is required):

```powershell
ssh -i "$HOME\Downloads\agentic-analyst-key.pem" azureuser@40.80.86.83 "cd /home/azureuser/projects/agentic-data-analyst && git status --short && git pull --ff-only origin main && bash deploy/deploy.sh --preflight"
ssh -i "$HOME\Downloads\agentic-analyst-key.pem" azureuser@40.80.86.83 "cd /home/azureuser/projects/agentic-data-analyst && bash deploy/deploy.sh --deploy"
ssh -i "$HOME\Downloads\agentic-analyst-key.pem" azureuser@40.80.86.83 "cd /home/azureuser/projects/agentic-data-analyst && bash deploy/monitor.sh"
```

The `git pull` step is appropriate only if the VM checkout has no tracked local edits; review its status first. The deployment script independently checks that state and exact CI. Do not run preflight/deploy against production until you have reviewed the release diff and backup location. After deployment, inspect the logged readiness checks and public endpoint. Production verification remains pending until those commands are executed on the VM.

## Local validation

On Linux or WSL with Bash 4+ and ShellCheck installed, run:

```bash
bash -n deploy/deploy.sh
bash -n deploy/backup.sh
bash -n deploy/monitor.sh
shellcheck deploy/deploy.sh deploy/backup.sh deploy/monitor.sh
python -m unittest discover -s tests -p test_deploy_scripts.py -v
```

ShellCheck is optional if it is not installed. GitHub Actions runs Bash syntax validation and invokes ShellCheck when present. Failure-path tests use a temporary Git repository and command stubs; they do not call Azure, Docker, or GitHub.
