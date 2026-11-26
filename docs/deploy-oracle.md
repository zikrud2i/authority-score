# Deploy the API on an Oracle Cloud Always Free VM

This runs the existing Docker setup on a free Oracle VM, with Caddy in front for HTTPS.
The end result is `https://scores.d2itechnology.com/v1/health` answering from the server.
Replace `scores.d2itechnology.com` with whichever hostname you choose.

Values you'll fill in as you go:

| Placeholder | Where it comes from |
|---|---|
| `<VM_IP>` | The VM's public IP (step 1) |
| `<KEY>` | Path to the private key Oracle gives you, e.g. `C:\Users\Zack\.ssh\oracle-scores.key` |

## 1. Create the VM (Oracle console)

1. **Menu → Compute → Instances → Create instance.**
2. **Name:** `authority-score`.
3. **Image:** Canonical Ubuntu 24.04.
4. **Shape:** Change shape → Ampere → `VM.Standard.A1.Flex`, **1 OCPU, 6 GB RAM** (2 OCPUs / 12 GB also fine).
   Reports say the Always Free Arm allowance was recently cut from 4 OCPUs / 24 GB to 2 OCPUs / 12 GB in total. Check the
   current figure on Oracle's *Always Free Resources* page and stay within it.
   If it says "Out of capacity", try another availability domain, or retry later.
5. **Networking:** keep the default new VCN and public subnet, and make sure **Assign a public IPv4 address** is on.
6. **SSH keys:** choose **Generate a key pair for me** and click **Save private key**.
   Move the file somewhere safe, e.g. `C:\Users\Zack\.ssh\oracle-scores.key`. Oracle won't show it again.
7. **Boot volume:** tick *Specify a custom boot volume size* and choose **100 GB**. That leaves room for the automatic
   refresh (step 10), which downloads about 10 GB and builds on the VM. Always Free includes 200 GB of block storage.
   The default of about 47 GB is enough only if you never build on the VM.
8. **Create**, wait until the state is *Running*, and copy the **Public IP address**.

Recommended: in **Billing → Upgrade and manage payment**, upgrade to *Pay As You Go*. Oracle can reclaim idle
Always Free VMs on free-trial accounts; Pay As You Go accounts aren't reclaimed, and you're still not charged while
you stay within Always Free limits. Add a budget alert (e.g. $1) under **Billing → Budgets** to be safe.

## 2. Open ports 80 and 443 in Oracle's firewall (console)

1. On the instance page, click the **Subnet** link, then the **Default Security List**.
2. **Add Ingress Rules**, twice:
   - Source CIDR `0.0.0.0/0`, IP protocol TCP, destination port `80`
   - Source CIDR `0.0.0.0/0`, IP protocol TCP, destination port `443`

Don't open port 8000. The API only listens on `127.0.0.1` and Caddy forwards to it.

## 3. Point a hostname at the VM (DNS)

At your DNS provider for `d2itechnology.com`, add an **A record**: `scores` → `<VM_IP>`.

No domain handy for testing? Use `<VM_IP with dashes>.sslip.io` (e.g. `129-146-1-2.sslip.io`). It resolves to the IP
automatically and works with HTTPS.

## 4. Connect over SSH (Windows PowerShell)

```powershell
ssh -i <KEY> ubuntu@<VM_IP>
```

If SSH refuses with *UNPROTECTED PRIVATE KEY FILE*, tighten the key's permissions and try again:

```powershell
icacls <KEY> /inheritance:r
icacls <KEY> /grant:r "$($env:USERNAME):(R)"
```

All remaining commands until step 6 run **on the VM**.

## 5. Set up the server

### 5.1 Packages

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install docker.io docker-compose-v2 caddy git python3-venv tmux
sudo usermod -aG docker ubuntu
exit
```

Reconnect with the same `ssh` command so the `docker` group applies.

### 5.2 Open 80/443 in the VM's own firewall

Oracle's Ubuntu images block everything except SSH with iptables, on top of the security list from step 2.

```bash
N=$(sudo iptables -L INPUT --line-numbers | awk '/REJECT/ {print $1; exit}')
sudo iptables -I INPUT "$N" -p tcp -m state --state NEW --dport 443 -j ACCEPT
sudo iptables -I INPUT "$N" -p tcp -m state --state NEW --dport 80 -j ACCEPT
sudo netfilter-persistent save
```

### 5.3 Get the code and set the API key

```bash
git clone https://github.com/zikrud2i/authority-score.git
cd authority-score
mkdir -p data
nano .env
```

Put one line in `.env`, using the **same key** WordPress already uses (it's in your local `.env`):

```
D2I_SCORE_API_KEY=<your key>
```

Save with `Ctrl+O`, `Enter`, `Ctrl+X`, then lock it down: `chmod 600 .env`.

## 6. Get the database onto the VM

Choose one way.

**A. Build it on the VM (recommended).** The VM downloads from Common Crawl much faster than a home connection
uploads. It takes about 30-60 minutes. Run it inside `tmux` so it keeps going if SSH drops:

```bash
cd ~/authority-score
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
chmod +x deploy/refresh.sh
tmux new -s build './deploy/refresh.sh; read -p "Done - press Enter"'
# detach with Ctrl+B then D, re-attach with: tmux attach -t build
```

It ends with `now serving cc-main-...`, and `data/scores.db` is in place.

**B. Upload the one you already built.** In PowerShell on your PC, from the project folder. This is 2.3 GB, so it
takes a while.

```powershell
cd "D:\Work\D2i Technology\project\tools\authority-score"
scp -i <KEY> data\scores.db ubuntu@<VM_IP>:authority-score/data/scores.db.new
```

Then on the VM:

```bash
cd ~/authority-score
mv data/scores.db.new data/scores.db
chmod 644 data/scores.db
```

Uploading as `.new` and renaming means a half-finished upload never replaces a working database.

## 7. Start the API

```bash
cd ~/authority-score
docker compose up -d --build
curl -s http://127.0.0.1:8000/v1/health
```

The health check should print the release and domain counts. The container restarts on its own after a reboot.

## 8. HTTPS with Caddy

```bash
sudo tee /etc/caddy/Caddyfile >/dev/null <<'EOF'
scores.d2itechnology.com {
    reverse_proxy 127.0.0.1:8000
}
EOF
sudo systemctl reload caddy
```

Caddy gets and renews the Let's Encrypt certificate itself. This only works once the DNS record from step 3 points at
the VM and ports 80/443 are open.

Test from your PC:

```powershell
curl.exe https://scores.d2itechnology.com/v1/health
curl.exe -H "X-D2i-Key: <your key>" "https://scores.d2itechnology.com/v1/score?url=moz.com"
```

## 9. Connect WordPress

In **Settings → DA PA Checker** (or `wp-config.php`), set the API URL to `https://scores.d2itechnology.com` and the key
to the same value as `D2I_SCORE_API_KEY`.

## 10. Automatic data refresh

Common Crawl publishes a new web graph roughly monthly. `deploy/refresh.sh` checks for one, and only when there is a
new release does it download, rebuild and swap in `data/scores.db`. No API restart is needed. The live WordPress site
notices the new release within an hour and stops serving old cached scores.

If you used 6B, first create the Python environment from 6A (`python3 -m venv ...` and `chmod +x`). Then:

```bash
crontab -e
# add this line (every Sunday 04:00 server time, UTC):
0 4 * * 0 $HOME/authority-score/deploy/refresh.sh >> $HOME/authority-score/refresh.log 2>&1
```

Check it with `tail -20 ~/authority-score/refresh.log`. Run `./deploy/refresh.sh --force` to rebuild now.

## Updating later

| What changed | On the VM |
|---|---|
| Code | `cd ~/authority-score && git pull && docker compose up -d --build` |
| Score weights in `config.yaml` | Same as code: pull, then rebuild/restart. Then **Clear cached results** in WordPress |
| New data release | Automatic (step 10). Manually: `./deploy/refresh.sh --force` |

## Troubleshooting

| Symptom | Check |
|---|---|
| `curl` to the hostname times out | Security list rules (step 2) and iptables rules (step 5.2) |
| Caddy can't get a certificate | `sudo journalctl -u caddy -n 50`. Usually DNS isn't pointing at the VM yet, or port 80 is blocked |
| `/v1/health` returns 503 | `data/scores.db` is missing or not readable: `ls -l ~/authority-score/data` |
| Container keeps restarting | `docker compose logs --tail 50`. Usually `.env` is missing the key |
| Refresh fails with `\r: command not found` | Windows line endings: `sed -i 's/\r$//' deploy/refresh.sh` |
| Refresh runs out of disk | `df -h`. Grow the boot volume (step 1.7) or delete old `data/cc-main-*` folders |
