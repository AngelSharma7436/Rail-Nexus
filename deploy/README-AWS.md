# Rail Nexus — AWS Cloud Deployment Architecture & Production Guide

This guide outlines how the **Rail Nexus** decision-support engine is containerized and deployed on **Amazon Web Services (AWS)** for high-availability Indian Railways divisional control rooms.

---

## 1. High-Level AWS Architecture

```
                                    +-----------------------+
                                    | Route 53 (DNS / Any)  |
                                    +-----------+-----------+
                                                |
                                                v
                               +--------------------------------+
                               | Application Load Balancer (ALB)|
                               |  - SSL / TLS Termination       |
                               |  - Health Checks (/api/scenario|
                               +----------------+---------------+
                                                |
                        +-----------------------+-----------------------+
                        |                                               |
                        v                                               v
         +-----------------------------+                 +-----------------------------+
         | AWS ECS Fargate Task (Zone A)|                 | AWS ECS Fargate Task (Zone B)|
         |  - Docker Container         |                 |  - Docker Container         |
         |  - FastAPI + Uvicorn        |                 |  - FastAPI + Uvicorn        |
         |  - Google OR-Tools CP-SAT   |                 |  - Google OR-Tools CP-SAT   |
         |  - Scikit-Learn Risk Model  |                 |  - Scikit-Learn Risk Model  |
         +--------------+--------------+                 +--------------+--------------+
                        |                                               |
                        +-----------------------+-----------------------+
                                                |
                +-------------------------------+-------------------------------+
                |                                                               |
                v                                                               v
+--------------------------------+                              +--------------------------------+
| Amazon RDS for PostgreSQL      |                              | Amazon S3 (Corridor Storage)   |
|  - Drop-in for SQLite audit log|                              |  - Long-term audit trail JSON  |
|  - Multi-AZ failover & replicas|                              |  - Historical sensor logs/CSV  |
|  - Real-time event persistence |                              |  - Pre-trained ML weights      |
+--------------------------------+                              +--------------------------------+
```

---

## 2. Step-by-Step Deployment Walkthrough

### Step 1: Build & Push Docker Container to Amazon ECR
1. Create a private repository in Amazon Elastic Container Registry (ECR):
   ```bash
   aws ecr create-repository --repository-name rail-nexus --region ap-south-1
   ```
2. Authenticate Docker with ECR:
   ```bash
   aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin <ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com
   ```
3. Build and tag the multi-architecture container:
   ```bash
   docker build -t rail-nexus:latest .
   docker tag rail-nexus:latest <ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com/rail-nexus:latest
   ```
4. Push image to ECR:
   ```bash
   docker push <ACCOUNT_ID>.dkr.ecr.ap-south-1.amazonaws.com/rail-nexus:latest
   ```

---

### Step 2: Serverless Compute with AWS ECS Fargate
1. **Cluster & Task Definition**:
   - Create an ECS Fargate cluster in region `ap-south-1` (Mumbai).
   - Allocate 1 vCPU and 2 GB Memory per task (more than sufficient for OR-Tools CP-SAT sub-second solves).
   - Expose port `8000`.
2. **Auto-Scaling Policy**:
   - Target tracking on Request Count per Target (ALB): scale from 2 to 10 tasks during shift handover peak windows.
3. **Application Load Balancer (ALB)**:
   - Forward HTTPS port 443 to target group port 8000.
   - Configure health check endpoint: `/api/scenario` (interval: 15s, healthy threshold: 2).

---

### Step 3: Production Persistence Swap-In (Amazon RDS PostgreSQL)
In local development and hackathon mode, Rail Nexus uses an embedded SQLite database (`rail_nexus.db`) for lightweight audit logging with zero database infrastructure overhead.

For Indian Railways zonal deployment:
1. Provision **Amazon RDS for PostgreSQL** (db.t4g.medium, Multi-AZ).
2. Set the environment variable:
   ```env
   DATABASE_URL=postgresql://rail_admin:<PASSWORD>@rail-nexus-db.c123.ap-south-1.rds.amazonaws.com:5432/railnexus
   ```
3. The audit logger automatically switches to the RDS connection pool while preserving identical query semantics.

---

### Step 4: S3 Audit Trail & Model Store
1. Create bucket `s3://rail-nexus-audit-archive-ap-south-1`.
2. Configure task IAM role with permissions:
   - `s3:PutObject` on `arn:aws:s3:::rail-nexus-audit-archive-ap-south-1/*`
3. Rail Nexus automatically exports nightly audit logs and solver telemetry to S3 via the optional `backend/cloud_export.py` module.
4. When credentials are not supplied (e.g. offline testing or local evaluation), the cloud export fails silently without blocking or delaying any solver requests.

---

### Step 5: Observability & CloudWatch Monitoring
- **Logs**: Container stdout/stderr streamed to AWS CloudWatch Logs (`/ecs/rail-nexus`).
- **Custom Metrics**:
  - `SolverExecutionTimeMs`: Alert if OR-Tools CP-SAT solve time exceeds 2,500ms.
  - `TrainConflictsEliminated`: Tracks corridor safety KPI.
  - `AuditLogVolume`: Tracks request throughput from COA, TMS, SMMS, and TDMS workspaces.
