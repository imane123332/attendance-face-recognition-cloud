# OpenStack Deployment Work Split — 3 People

This file divides the **remaining OpenStack deployment work** into 3 independent workstreams.

Goal: each person can work without waiting for the others. We use frozen names/values below as the shared contract. The only moment where the 3 parts meet is the final integration at the end.

---

## 0) Frozen shared decisions — DO NOT CHANGE ALONE

These values are fixed so nobody blocks another person:

| Item | Fixed value |
|---|---|
| GitHub repo | `https://github.com/imane123332/attendance-face-recognition-cloud.git` |
| Main branch | `main` |
| K8s namespace | `attendance` |
| OpenStack project | `attendance` |
| OpenStack service user | `attendance-svc` |
| Keystone roles | `member`, plus optional `teacher` / `attendance_admin` |
| Swift containers | `attendance-photos`, `student-references` |
| Kafka topics | `attendance.photo.uploaded`, `attendance.face.recognized`, `attendance.sheet.generated` |
| Heat stack name | `attendance-stack` |
| Heat network | `attendance-net` |
| Heat subnet | `10.50.0.0/24` |
| VM names | `k8s-master`, `k8s-worker-1`, `k8s-worker-2`, `postgres-db` |
| DB name/user | `attendance` / `attendance` |
| Image prefix | `ghcr.io/imane123332/attendance-*` |
| Frontend URL | NodePort or `attendance.local` if Ingress works |
| Face model | `Facenet` via DeepFace |
| Storage backend in K8s | `swift` |

Secrets are **not committed**. Each person uses placeholders and fills real values only in local files.

---

## 1) Person 1 — OpenStack Infrastructure Owner

**Branch:** `deploy/openstack-infra`

**Owns:** DevStack, Keystone, Swift, Glance, Neutron, Heat, Nova VMs, k3s installation.

**Does NOT touch:** application code, Dockerfiles, `infra/k8s/`, demo photos.

### Tasks

#### A. DevStack installation
- [ ] Install DevStack on Ubuntu using `infra/devstack/local.conf`.
- [ ] Confirm these services are active:
  ```powershell
  source openrc admin admin
  openstack service list
  openstack endpoint list
  ```
  Required: Keystone, Nova, Neutron, Glance, Swift, Heat.

#### B. Keystone IAM setup
- [ ] Create project:
  ```bash
  openstack project create attendance
  ```
- [ ] Create service user:
  ```bash
  openstack user create --project attendance --password <STRONG_PASSWORD> attendance-svc
  ```
- [ ] Add role:
  ```bash
  openstack role add --project attendance --user attendance-svc member
  ```
- [ ] Optional roles:
  ```bash
  openstack role create teacher
  openstack role create attendance_admin
  ```
- [ ] Save credentials locally in `deployment-info-private.md` — **do not commit**.

#### C. Swift object storage
- [ ] Create containers:
  ```bash
  openstack container create attendance-photos
  openstack container create student-references
  openstack container list
  ```
- [ ] Test upload/list:
  ```bash
  echo "test" > /tmp/test.txt
  openstack object create attendance-photos /tmp/test.txt
  openstack object list attendance-photos
  ```
- [ ] Record the public Keystone URL, usually:
  ```text
  http://<DEVSTACK_HOST_IP>:5000/v3
  ```

#### D. Glance image
- [ ] Download/upload Ubuntu cloud image:
  ```bash
  wget -O /tmp/ubuntu-22.04.img https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img
  openstack image create ubuntu-22.04 --disk-format qcow2 --container-format bare --file /tmp/ubuntu-22.04.img --public
  ```

#### E. Heat infrastructure
- [ ] Create keypair:
  ```bash
  openstack keypair create attendance-key > attendance-key.pem
  chmod 600 attendance-key.pem
  ```
- [ ] Create stack:
  ```bash
  openstack stack create -t infra/heat/stack.yaml \
    --parameter key_name=attendance-key \
    --parameter image=ubuntu-22.04 \
    attendance-stack
  ```
- [ ] Verify:
  ```bash
  openstack stack show attendance-stack
  openstack stack output list attendance-stack
  openstack stack output show attendance-stack --all
  ```
- [ ] Confirm VMs exist:
  ```bash
  openstack server list
  ```

#### F. Kubernetes on Nova VMs
- [ ] SSH into `k8s-master` using floating IP.
- [ ] Install k3s on master:
  ```bash
  curl -sfL https://get.k3s.io | sh -
  sudo cat /var/lib/rancher/k3s/server/node-token
  ```
- [ ] Install k3s on workers:
  ```bash
  curl -sfL https://get.k3s.io | K3S_URL=https://<MASTER_PRIVATE_IP>:6443 K3S_TOKEN=<TOKEN> sh -
  ```
- [ ] Verify:
  ```bash
  kubectl get nodes
  ```
  All nodes must be `Ready`.

#### G. Person 1 final output
Create a **private** file `deployment-info-private.md` containing:
- DevStack host IP
- Keystone URL
- Master floating IP
- Master/private worker IPs
- DB private IP
- Keystone service user/password
- SSH key location

This file must stay untracked.

### Done when
- OpenStack services are running.
- Swift containers exist and are tested.
- Heat stack created.
- VMs running.
- k3s cluster Ready.
- Screenshots saved for evidence.

---

## 2) Person 2 — Containers + Kubernetes Manifests Owner

**Branch:** `deploy/container-k8s`

**Owns:** Docker images, GHCR push, Kubernetes manifests, ConfigMap/Secret templates, Ingress, HPA, CI image names.

**Does NOT touch:** DevStack install, Keystone/Swift creation, Heat stack, demo photos.

### Tasks

#### A. Build all Docker images locally
From repo root:

```powershell
docker build -t ghcr.io/imane123332/attendance-auth:latest services/auth-service
docker build -t ghcr.io/imane123332/attendance-student:latest services/student-service
docker build -t ghcr.io/imane123332/attendance-face:latest services/face-recognition-service
docker build -t ghcr.io/imane123332/attendance-attendance:latest services/attendance-service
docker build -t ghcr.io/imane123332/attendance-notification:latest services/notification-service
docker build -t ghcr.io/imane123332/attendance-frontend:latest services/frontend
```

#### B. Push images to GHCR
```powershell
docker login ghcr.io -u imane123332
docker push ghcr.io/imane123332/attendance-auth:latest
docker push ghcr.io/imane123332/attendance-student:latest
docker push ghcr.io/imane123332/attendance-face:latest
docker push ghcr.io/imane123332/attendance-attendance:latest
docker push ghcr.io/imane123332/attendance-notification:latest
docker push ghcr.io/imane123332/attendance-frontend:latest
```

If the repo is private, make sure GHCR package visibility is accessible to the cluster or use an image pull secret.

#### C. Fix Kubernetes manifests
Work only in `infra/k8s/`.

- [ ] Make sure all image names match the GHCR names above.
- [ ] Update `configmap.yaml`:
  - `OS_AUTH_URL=http://KEYSTONE_HOST_IP:5000/v3` — keep placeholder for now.
  - `SWIFT_CONTAINER_PHOTOS=attendance-photos`
  - `SWIFT_CONTAINER_REFERENCES=student-references`
  - `STORAGE_BACKEND=swift`
  - `KAFKA_BOOTSTRAP_SERVERS=kafka:9092`
- [ ] Keep `secret.example.yaml` as a template.
- [ ] Create `.gitignore` entry for real `infra/k8s/secret.yaml`.
- [ ] If needed, add a Kubernetes Service/Endpoints so the app can reach Keystone outside the cluster.
  - Use placeholder `KEYSTONE_HOST_IP` and fill it during final integration.
- [ ] Verify HPA exists for `face-recognition-service` and `attendance-service`.
- [ ] Verify Ingress has `proxy-body-size: 20m` for photo uploads.

#### D. Validate manifests without a cluster
If Person 1’s cluster is not ready yet:

```bash
kubectl apply -k infra/k8s/ --dry-run=client
```

or check YAML syntax manually.

#### E. Update CI
- [ ] Confirm `.github/workflows/ci.yml` uses the same image names.
- [ ] Do not commit real secrets.

#### F. Person 2 final output
Write `docs/k8s-deployment-notes.md` with:
- image list
- exact `kubectl apply` commands
- list of placeholders that must be filled at integration
- any manifest changes made

### Done when
- All 6 images pushed to GHCR.
- K8s manifests use the correct image names.
- Secret template exists and real secrets are not committed.
- ConfigMap/Keystone placeholder is clear.
- Manifests pass dry-run/syntax check.
- Screenshots saved for evidence.

---

## 3) Person 3 — Demo Data + Validation + Evidence Owner

**Branch:** `deploy/demo-evidence`

**Owns:** demo data, end-to-end test checklist, evidence template, report skeleton, screenshots/video plan.

**Does NOT touch:** DevStack config, Heat stack, Kubernetes manifests, Dockerfiles.

### Tasks

#### A. Prepare demo data locally
Create a local folder (do **not** commit real student faces):

```text
demo-data/
  official_list.csv
  photos/
```

`official_list.csv`:

```csv
student_number
S001
S002
S003
S004
S005
```

Prepare:
- 3–5 reference face photos with consent/synthetic/public-domain images.
- 1 group photo containing some of those students.
- The official CSV list.

Important: real biometric photos should not be pushed to public GitHub unless you have clear permission.

#### B. Write the end-to-end test checklist
Create `docs/e2e-test-checklist.md` with these steps:

- [ ] Login
- [ ] Create module
- [ ] Create students
- [ ] Enroll students
- [ ] Upload reference photos
- [ ] Import official CSV
- [ ] Upload group photo
- [ ] Wait for session `COMPLETED`
- [ ] View P/A records
- [ ] Export CSV
- [ ] Confirm Swift objects exist
- [ ] Confirm PostgreSQL records exist

#### C. Prepare evidence template
Create `docs/evidence-checklist.md` listing required screenshots:

- `openstack service list`
- `openstack container list`
- `openstack object list attendance-photos`
- `openstack object list student-references`
- `openstack stack show attendance-stack`
- `openstack server list`
- `kubectl get nodes`
- `kubectl -n attendance get pods,svc,hpa`
- frontend login/demo
- P/A table
- exported CSV
- PostgreSQL `attendance_records`

#### D. Prepare final report skeleton
Create `docs/final-report-template.md` using existing docs:
- title page
- team members
- course name
- objective
- architecture diagram from `docs/architecture.md`
- cloud concept justification from `docs/justification-cloud.md`
- deployment steps
- demo steps
- screenshots
- conclusion

#### E. Local rehearsal if Docker works
- [ ] Run the local demo flow if Docker is available.
- [ ] Record any app bugs found in `docs/bugs-found.md`.
- [ ] Do not fix infrastructure or K8s files; just report issues to the owner.

#### F. Person 3 final output
- `demo-data/` local only
- `docs/e2e-test-checklist.md`
- `docs/evidence-checklist.md`
- `docs/final-report-template.md`
- `docs/bugs-found.md` if any

### Done when
- Demo data ready.
- Test checklist ready.
- Evidence checklist ready.
- Report skeleton ready.
- Ready to run the final demo during integration.

---

## 4) Final integration — all 3 together

This is the only part that requires everyone.

### Step 1 — Person 1 shares private deployment info
Send securely:
- Keystone URL
- master floating IP
- SSH key
- Keystone credentials
- Swift credentials

Do **not** paste secrets in GitHub issues or commit them.

### Step 2 — Person 2 fills placeholders and deploys
Replace `KEYSTONE_HOST_IP` and any secret placeholders, then:

```bash
kubectl apply -k infra/k8s/
kubectl -n attendance get pods,svc,hpa
kubectl -n attendance get ingress
```

Wait until pods are `Running` and ready.

### Step 3 — Person 3 runs the demo
Follow `docs/e2e-test-checklist.md` and capture all evidence from `docs/evidence-checklist.md`.

### Step 4 — Final verification
Confirm:

```text
photo -> Swift -> Kafka -> face recognition -> PostgreSQL -> P/A list -> CSV export
```

Check Swift:

```bash
openstack object list attendance-photos
openstack object list student-references
```

Check PostgreSQL:

```sql
SELECT * FROM attendance_sessions;
SELECT student_id, status, confidence FROM attendance_records;
```

Check Kubernetes:

```bash
kubectl -n attendance get pods,svc,hpa
```

---

## 5) Conflict rules

To keep the work independent:

| Person | Allowed to edit | Must not edit |
|---|---|---|
| Person 1 | `infra/devstack/`, `infra/heat/`, `docs/deploiement-devstack.md`, private deployment info | `infra/k8s/`, `services/`, demo data |
| Person 2 | `infra/k8s/`, Dockerfiles, requirements files, `.github/workflows/`, `docs/k8s-deployment-notes.md` | DevStack/Heat, demo data |
| Person 3 | `docs/e2e-test-checklist.md`, `docs/evidence-checklist.md`, `docs/final-report-template.md`, `docs/bugs-found.md`, local `demo-data/` | `infra/`, `services/`, Dockerfiles |

Everyone works on their own branch:

```powershell
git checkout -b deploy/openstack-infra      # Person 1
git checkout -b deploy/container-k8s         # Person 2
git checkout -b deploy/demo-evidence         # Person 3
```

**Do NOT merge into `main` yet.** Keep working on your branch until the full flow works. We will merge all branches into `main` only at the end, after the final integration and validation. You may open a Pull Request for review, but keep it open and do not merge it before the final validation.

---

## 6) Definition of done

The OpenStack deployment part is complete when:

- [ ] DevStack services are running.
- [ ] Keystone project/user/roles exist.
- [ ] Swift containers exist and contain demo objects.
- [ ] Heat stack created successfully.
- [ ] Nova VMs are running.
- [ ] k3s cluster nodes are Ready.
- [ ] All Docker images pushed to GHCR.
- [ ] Kubernetes manifests applied.
- [ ] Pods are Running.
- [ ] Full demo works on the cloud deployment.
- [ ] P/A CSV exported.
- [ ] Evidence screenshots saved.
- [ ] Final report completed.
