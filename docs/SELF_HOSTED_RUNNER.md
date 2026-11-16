# Run the automatic tests on your own PC (free)

GitHub's free test minutes ran out, so every check on a pull request fails in a few seconds. This guide turns your Windows PC into a "runner": GitHub hands it the test job, your PC runs it, and the result shows up on the pull request as usual. It costs nothing. You do this **once**.

The PC must be **on, awake and connected to the internet** whenever a pull request is waiting for its checks.

## Before you start (about 10 minutes)

Install these if they are not there already (you probably have most of them):

1. **Git for Windows** (https://git-scm.com/download/win). Keep the default options. It also gives the runner the `bash` it needs.
2. **Docker Desktop** (https://www.docker.com/products/docker-desktop). Open it once and wait until it says "Engine running". In Settings > General tick **Start Docker Desktop when you sign in**.
3. **Python 3.13** (https://www.python.org/downloads/ , the 3.13.x installer). On the first screen tick **Add python.exe to PATH**, then Install. Check with `python --version` in a new PowerShell window. (GitHub's own Python installer needs admin rights, so on your PC the tests use this one.)
4. Node.js 22 is downloaded automatically by the tests.

Check Docker works: open **PowerShell** and run `docker version`. You should see both a Client and a Server section.

Then, if you ever see "running scripts is disabled", allow scripts to run (the Python installer used by the tests is a PowerShell script, and Windows blocks those by default). In **PowerShell as Administrator** run:
```
Set-ExecutionPolicy -Scope LocalMachine -ExecutionPolicy RemoteSigned -Force
```

## One-time setup

1. In your browser open the repo on GitHub: **Settings > Actions > Runners > New self-hosted runner**.
2. Choose **Windows** and **x64**. GitHub shows a list of commands with a long **token**. Keep this page open. The token expires after about an hour.
3. Open **PowerShell as Administrator** (Start menu, type PowerShell, right click, Run as administrator).
4. Make a folder for the runner **outside the project folder, with no spaces anywhere in its path** (so not under `C:\Users\Your Name\...`; the Python installer in the tests breaks on spaces) and go into it:
   ```
   mkdir C:\actions-runner
   cd C:\actions-runner
   ```
5. Copy and run the **Download** commands from the GitHub page (they download and unzip the runner into this folder).
6. Run the **Configure** command from the GitHub page, but add the label and service flags. It looks like this (use your own token from the page):
   ```
   .\config.cmd --url https://github.com/k-raj-25/crm-wala --token YOUR_TOKEN --labels crm-pc --name crm-pc --runasservice
   ```
   Answer the questions: press Enter to accept the default runner group and work folder. When asked "Would you like to run the runner as service?" answer **Y**. When asked for the account to run it as, **do not use the default** (NETWORK SERVICE has no access to Docker or the registry, and the tests fail). Type your own Windows user name (like `PCNAME\YourName`, or `.\YourName`) and your Windows password.
   To change this later without redoing everything: press Win+R, type `services.msc`, find **GitHub Actions Runner (...crm-pc)**, right click > Properties > **Log On** > "This account", enter your user and password, OK, then right click > Restart.
7. Check it: back on GitHub, **Settings > Actions > Runners** should list **crm-pc** with a green dot and **Idle**. Idle means online and waiting for work.
8. Tell the workflow to use it. In GitHub go to **Settings > Secrets and variables > Actions > Variables tab > New repository variable**:
   - Name: `CI_RUNNER`
   - Value: `["self-hosted","crm-pc"]` (copy it exactly, with the square brackets and quotes)
9. Make sure this change (`.github/workflows/tests.yml`) is on the branch you test. Open any pull request that has it and the **tests** check should switch to "Queued", then "In progress", on your PC.

## How to know it is working

- **Settings > Actions > Runners**: crm-pc shows **Active** while a test runs and **Idle** when it is waiting.
- On a pull request, the **tests** check shows a yellow spinner for roughly 10 to 25 minutes, then green or red. A check that fails in 3 seconds means GitHub could not run it at all (no minutes, or `CI_RUNNER` mistyped).
- To run it without a pull request: **Actions > tests > Run workflow**.

## Start, stop, check

Run these in PowerShell as Administrator. The service name is shown by `Get-Service actions.runner.*`.

- Check: `Get-Service actions.runner.*`
- Stop (no tests will run, pull requests will wait in "Queued"): `Stop-Service actions.runner.*`
- Start again: `Start-Service actions.runner.*`
- The service starts by itself when Windows starts.

To go back to GitHub's own machines (for example when you get new minutes): delete the `CI_RUNNER` variable. No file change is needed.

## Safety (please read)

- A runner runs the code of whatever pull request it is given, **on your PC, with your files around it**. Only use it on a **private repository** or when only people you trust can open pull requests.
- **Never use it for a public repository that accepts pull requests from forks.** Anyone could send code that runs on your PC. If the repo ever becomes public, delete the `CI_RUNNER` variable and remove the runner.
- Do not store the runner folder inside the project folder, and do not run it as a Windows administrator account.
- The tests start their **own throwaway Postgres and Redis containers** (names `ci-pg-...` and `ci-redis-...`, ports 55432 and 56379) and remove them at the end. They never touch your development database (`crm-pg` on 5433) or anything on 5432 or 6379.

## Troubleshooting

| What you see | What to do |
|---|---|
| `setup-python` fails with `'C:\Users\Kamal' is not recognized` | The runner folder path has a space in it. Remove the runner (see the last section) and set it up again in `C:\actions-runner`. |
| `running scripts is disabled on this system` | Run the `Set-ExecutionPolicy` command from "Before you start", then re-run the check. |
| `docker: command not found` | Docker Desktop is not installed or not started. Start it, then restart the runner service (`Restart-Service actions.runner.*`) so it sees the new PATH. |
| Runner shows **Offline** | The service is stopped or the PC is asleep. Run `Start-Service actions.runner.*`, make sure the PC is not sleeping. |
| Check stays **Queued** forever | Runner is offline, or the label does not match. The label must be exactly `crm-pc`, and `CI_RUNNER` must be `["self-hosted","crm-pc"]`. |
| "Cannot connect to the Docker daemon", `docker: command not found`, or `Requested registry access is not allowed` | The runner service is running as the wrong account. Switch it to your own Windows user (see step 6: Services > Log On > This account), then restart it. Also make sure Docker Desktop is open and shows "Engine running". |
| "port is already allocated" for 55432 or 56379 | A leftover test container. In PowerShell run: `docker ps -aq --filter name=ci- | ForEach-Object { docker rm -f $_ }`. |
| "bash: command not found" | Install Git for Windows, then restart the runner service so it sees the new PATH. |
| Tests fail only on the PC but pass for others | Open the failed run on GitHub, **Artifacts > e2e-report-and-screenshots** shows screenshots. Very slow PC? Close heavy apps while tests run. |
| Disk filling up | Docker images and the runner `_work` folder grow. Run `docker system prune -f` now and then. |
| Runner needs updating | It updates itself. If it will not, download the newest runner (step 5) into a new folder and configure again. |

## Remove the runner

1. GitHub: **Settings > Actions > Runners > crm-pc > Remove**, copy the token it shows.
2. PowerShell as Administrator: `cd C:\actions-runner` then `.\config.cmd remove --token THAT_TOKEN`.
3. Delete the `CI_RUNNER` variable.
