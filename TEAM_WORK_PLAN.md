# Team Work Plan — Attendance Face Recognition (Cloud Project)

**Repo:** https://github.com/imane123332/attendance-face-recognition-cloud.git  
**Team:** 2 people  
**Goal:** deliver a working demo (local + OpenStack DevStack) and the required report/evidence.

---

## 0) Setup (both do this first)

1. Clone the repo:
   ```powershell
   git clone https://github.com/imane123332/attendance-face-recognition-cloud.git
   cd attendance-face-recognition-cloud
   ```
2. Copy env file:
   ```powershell
   cp .env.example .env
   ```
3. Make sure Docker Desktop is running, then start the project:
   ```powershell
   docker compose up --build -d
   ```
   > First build is slow (face-recognition service installs TensorFlow/DeepFace). Wait until all containers are up.
4. Open:
   - Frontend: http://localhost:3000
   - Auth API docs: http://localhost:8001/docs
   - Student API docs: http://localhost:8002/docs
   - Attendance API docs: http://localhost:8004/docs
5. Demo login:
   - `teacher@demo.local` / `teacher123`
   - `admin@demo.local` / `admin123`

**Read first (both):** `README.md`, `docs/guide-utilisation.md`, `docs/architecture.md`, `docs/justification-cloud.md`, `docs/deploiement-devstack.md`.

**Git rule:** do not push directly to `main`. Use branches + Pull Requests:
```powershell
git checkout -b feature/<your-task>
# work...
git add .
git commit -m "describe change"
git push -u origin feature/<your-task>
```

---

## 1) Task split (2 people)

## Person 1 — App / Local Demo / Report Lead

### A. Local validation (priority 1)
- [ ] Run `docker compose up --build -d` and confirm all containers start (`docker compose ps`).
- [ ] Test the full end-to-end flow:
  - [ ] Login
  - [ ] Create a module
  - [ ] Create students (3–5)
  - [ ] Enroll students in the module
  - [ ] Upload reference photo for each student (stored in Swift/local storage backend)
  - [ ] Import official list CSV (column: `student_number`)
  - [ ] Upload group photo (create attendance session)
  - [ ] Verify Kafka processing completed (session becomes `COMPLETED`)
  - [ ] View P/A records and export CSV
- [ ] Note any bugs/errors and fix them (API errors, CORS, file paths, matching threshold, UI issues).

### B. Demo data & UI readiness
- [ ] Prepare demo data pack:
  - 3–5 clear reference face photos (1 per student)
  - 1 group photo (some present, some absent)
  - 1 official list CSV (`sql/` or `demo/` folder)
- [ ] Make the UI demo-ready (simple, not fancy):
  - clear labels/messages
  - loading/status visible after upload
  - P/A table easy to read
  - (optional) photo preview
- [ ] Write a short "how to demo in 5 minutes" section/script (can be added to `docs/guide-utilisation.md`).

### C. Evidence & report
- [ ] Capture local demo evidence (screenshots/video):
  - login + module/students setup
  - reference photo upload
  - official list import
  - group photo upload
  - session result P/A + CSV export
  - Docker containers running (`docker compose ps`)
  - Kafka/log proof (face-recognition & attendance logs)
  - PostgreSQL records (`attendance_sessions`, `attendance_records`)
- [ ] Assemble final PDF/report from `docs/` (add team names, course name, date, screenshots, conclusion).
- [ ] (Optional) prepare short presentation slides.

**Person 1 deliverables:** working local demo, demo data, bug fixes, screenshots/video, final report/PDF.

---

## Person 2 — DevStack / Cloud / Deployment Lead

### A. DevStack setup (priority 1)
- [ ] Install DevStack on an Ubuntu VM/machine using `infra/devstack/local.conf` (Swift + Heat enabled).
- [ ] Verify OpenStack services are running:
  - Keystone, Nova, Neutron, Glance, Swift, Heat
  - commands: `openstack service list`, `openstack endpoint list`
- [ ] Create Keystone project/user/roles for the app:
  - project: `attendance`
  - service user: `attendance-svc`
  - roles: `member` (and `teacher` / `attendance_admin` if used)

### B. Swift & storage
- [ ] Create Swift containers:
  - `attendance-photos`
  - `student-references`
- [ ] Test Swift manually (upload/list object) and confirm access works.
- [ ] Set app config to Swift backend (`STORAGE_BACKEND=swift`) and provide real `OS_*` credentials.

### C. Infra & Kubernetes deployment
- [ ] Provision infra with Heat:
  - `openstack stack create -t infra/heat/stack.yaml ... attendance-stack`
- [ ] Install Kubernetes on Nova VMs (k3s recommended for lab).
- [ ] Build and push Docker images to a registry (GHCR):
  - auth, student, face-recognition, attendance, notification, frontend
- [ ] Configure K8s deployment:
  - update `infra/k8s/configmap.yaml` (real endpoints)
  - create real `infra/k8s/secret.yaml` from `secret.example.yaml` (DB/JWT/Keystone/Swift secrets) — **do not commit real secrets**
- [ ] Deploy:
  ```bash
  kubectl apply -k infra/k8s/
  kubectl -n attendance get pods,svc,hpa
  ```
- [ ] Initialize DB on cluster:
  - apply `sql/001_schema.sql`
  - apply `sql/002_seed.sql`

### D. Cloud demo evidence
- [ ] Run the same end-to-end demo on DevStack/K8s.
- [ ] Confirm photo objects are stored in Swift (`openstack object list attendance-photos` / `student-references`).
- [ ] Capture evidence/screenshots:
  - OpenStack services list
  - Heat stack outputs/resources
  - Swift containers + objects
  - `kubectl -n attendance get pods,svc,hpa`
  - app demo running on cloud
  - PostgreSQL attendance records

**Person 2 deliverables:** DevStack running, Swift/K8s deployment, cloud demo working, infra screenshots.

---

## 2) Shared responsibilities (both)

- [ ] Review each other's PRs before merge.
- [ ] Keep docs updated if anything changes (`docs/` and `README.md`).
- [ ] Do one full rehearsal demo together (5–10 min).
- [ ] Make sure the final demo shows the required flow:
  **photo -> Swift -> Kafka -> face recognition -> PostgreSQL -> P/A list -> CSV export**

---

## 3) Evidence / deliverables checklist (final)

- [ ] Application works (local and/or DevStack demo).
- [ ] Architecture schema (PostgreSQL + Swift + OpenStack) — `docs/architecture.md`.
- [ ] Technical justification of cloud concepts — `docs/justification-cloud.md`.
- [ ] User guide + full demo flow — `docs/guide-utilisation.md`.
- [ ] DevStack deployment guide — `docs/deploiement-devstack.md`.
- [ ] Screenshots/video: full flow + Swift objects + PostgreSQL records + K8s pods/HPA.
- [ ] Final PDF/report with team names, course, screenshots, and conclusion.
- [ ] (Optional) slides.

---

## 4) Do we need UI design?

**We need a UI, but not a fancy design.**

- The assignment requires a **web or mobile interface** to send the photo — so a UI is required.
- A **simple, functional web UI is enough** (already in `services/frontend/index.html`).
- Grading focus is mainly: cloud architecture, microservices, OpenStack/Swift/PostgreSQL/Kafka, security, and a working demo.
- **Recommended (quick polish only):** clear labels, loading/status, readable P/A table, photo preview. Do not spend time on fancy design unless everything else is finished.

---

## 5) Definition of "done"

The project is done when:
- [ ] The full flow works end-to-end.
- [ ] Photos are stored in Swift (not in PostgreSQL).
- [ ] PostgreSQL contains the structured data and P/A attendance records.
- [ ] Kafka events are used in the processing flow.
- [ ] The app is deployed/demoed on OpenStack DevStack (or fully prepared with evidence).
- [ ] The report + screenshots are ready to submit.
