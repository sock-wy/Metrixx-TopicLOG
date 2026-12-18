# Moving Topic Log off the woocargo Coolify

Today: our Azure VM (`azure-mycastdev-01jpm`, 52.159.72.223) runs Topic Log, but woocargo's Coolify (cool.woocargo.com) controls it over SSH:
it builds the image, runs the container and its Traefik proxy (`coolify-proxy`), and holds the environment variables.
After this: the VM runs Topic Log with Docker Compose + Caddy (HTTPS), deploys come from GitHub Actions, and woocargo has no access.

Data does not move: the new container mounts the same Docker volume.

What runs on the VM (checked Dec 17): the Topic Log container (Coolify-built), **mpb-playbook** (Market Playbook, started by hand with `docker run`,
port 8790, on the `coolify` Docker network, keys in /etc/mpb-playbook.env, source in ~/mpb-playbook), and Coolify's own
`coolify-proxy` (Traefik, ports 80/443/8080), `coolify-sentinel`, `coolify-proxy-error-pages`. Nothing on port 3000 (~/rocketchat-compose is not running).
The Playbook container is **not** touched: Caddy takes over its address (playbook.52.159.72.223.sslip.io) by joining the `coolify` network.

| Phase | What | Downtime | Time |
|---|---|---|---|
| 1 Prepare | backup, clone, `.env`, pre-build, GitHub secrets, open port 443 | none | ~1 h |
| 2 Switch | cut woocargo's SSH key, stop the old containers, start ours | ~5–10 min | ~20 min |
| 3 Clean up | after one good scheduled pull: remove leftovers, security updates, reboot | ~3 min (reboot) | ~30 min |

Never switch or reboot between 05:50–06:15 or 15:05–15:30 Chicago time (scheduled pulls). `deploy.sh` refuses to restart in those windows.

---

## 1 · Prepare (no downtime, any time)

```bash
ssh <you>@52.159.72.223

# 1.1 what runs now (send this output to Claude; it has no secrets)
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'
docker volume ls | grep -i topic
docker compose version            # needs v2; if missing: sudo apt install -y docker-compose-plugin
groups | grep -q docker || { sudo usermod -aG docker "$USER"; echo "log out and back in"; }

# 1.2 backup the data volume (adjust the name if 1.1 shows a different one)
VOL=fqehb6gsbdocq42raa582rtq-topic-log-datatopiclog-data
mkdir -p ~/backup
docker run --rm -v "$VOL":/data:ro -v ~/backup:/b alpine tar czf /b/topiclog-data-$(date +%F).tgz -C /data .
ls -lh ~/backup

# 1.3 the code
git clone https://github.com/sock-wy/metrixx-topiclog ~/topiclog
cd ~/topiclog && git fetch origin deploy && git checkout --force origin/deploy

# 1.4 keys: copy every variable from Coolify › topic-log › Environment Variables
cp deploy/.env.example deploy/.env && chmod 600 deploy/.env
nano deploy/.env                  # paste values; set TOPICLOG_VOLUME to the name from 1.1

# 1.5 build the image now, so the switch is fast (does not touch the running app)
cd deploy && docker compose build topiclog
```

1.6 **GitHub Actions key** (so "部署" works without Coolify):
```bash
ssh-keygen -t ed25519 -f ~/.ssh/gh_deploy -N '' -C github-actions-deploy
cat ~/.ssh/gh_deploy.pub >> ~/.ssh/authorized_keys
cat ~/.ssh/gh_deploy              # copy this private key into the secret below, then: rm ~/.ssh/gh_deploy
```
GitHub › sock-wy/metrixx-topiclog › Settings › Secrets and variables › Actions › New repository secret:
`VM_HOST` = `52.159.72.223`, `VM_USER` = your SSH user, `VM_SSH_KEY` = the private key.

1.7 **Azure port 443**: Azure portal › the VM › Networking › Inbound port rules: allow TCP 443 (80 is already open; Caddy needs both).

---

## 2 · Switch (~10 min downtime)

```bash
# 2.1 cut woocargo off first, so its Coolify can't restart its proxy behind our back
cp ~/.ssh/authorized_keys ~/.ssh/authorized_keys.bak
grep -n . ~/.ssh/authorized_keys  # find woocargo's / Coolify's key (comment often "coolify" or a woocargo address)
sed -i '/coolify/d' ~/.ssh/authorized_keys     # or delete that line by hand; check root's file too: sudo grep -n . /root/.ssh/authorized_keys

# 2.2 stop the Coolify containers and keep them stopped
OLD=$(docker ps -q --filter name=fqehb6gsbdocq42raa582rtq)
docker update --restart=no coolify-proxy $OLD
docker stop coolify-proxy $OLD
docker ps --format '{{.Names}}' | grep -i coolify && docker stop $(docker ps -q --filter name=coolify)

# 2.3 start ours
SWITCH=1 ~/topiclog/deploy/deploy.sh deploy    # "Healthy." at the end (SWITCH=1 only this once)
```

2.4 **Check**: open https://topiclog.52.159.72.223.sslip.io (first load takes ~20 s while Caddy gets the certificate).
Sign in, then look at: last pull time, Library (old MP3/MP4s), Support › Daily picks (history back to Oct). The old http://fqehb6…sslip.io address was turned off on Dec 17.
Also open https://playbook.52.159.72.223.sslip.io and ask the Playbook one question.

**Roll back** (if anything is wrong): `cd ~/topiclog/deploy && docker compose down && docker start coolify-proxy $OLD`, and `cp ~/.ssh/authorized_keys.bak ~/.ssh/authorized_keys` if woocargo must manage it again.

---

## 3 · Clean up (after the next scheduled pull looks right)

```bash
docker rm coolify-proxy $OLD 2>/dev/null; docker ps -a --filter name=coolify -q | xargs -r docker rm
# keep the Docker network named "coolify": mpb-playbook and Caddy use it
sudo rm -rf /data/coolify          # Coolify's files on this VM (our data is a Docker volume, not in here)
docker image prune -af
sudo apt update && sudo apt upgrade -y && sudo reboot      # the 4 pending security updates; containers come back by themselves
```
Then in woocargo's Coolify (if you still have a login): delete the topic-log resource and the server. Tell Dimitris the VM is now self-managed.

---

## After the move: deploying

- Claude (or anyone with push access): `git push origin feat/dashboard:deploy` → the "Deploy to VM" Action runs `deploy.sh` on the VM.
- Or GitHub › Actions › Deploy to VM › Run workflow (tick "force" to deploy inside a pull window).
- On the VM by hand: `~/topiclog/deploy/deploy.sh deploy`.
- Logs: `cd ~/topiclog/deploy && docker compose logs -f --tail 100 topiclog`.
- A real domain later: point an A record (e.g. topiclog.metrixx.ai) at 52.159.72.223, set `TOPICLOG_DOMAIN` in `deploy/.env`, run `docker compose up -d caddy`.
