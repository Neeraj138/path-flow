# Step 7 · Temporary AWS EKS deployment

**Status on 29 December 2026: deployed, verified and removed.** PathFlow ran one full slide in Clinical Mode on a real EKS 1.36 cluster. The environment existed for about 31 minutes. Teardown destroyed all 71 resources and the leftover checks found none. See [live results](#live-results).

This is a short-lived research environment to prove the chart on a real cluster, then remove it. It is not a production design.

## What gets created

The plan adds 71 Terraform resources in ap-south-1. Most are free wiring such as routes, security group rules and IAM.

| Part | Choice |
|---|---|
| Network | New VPC, two AZs, private nodes, one NAT gateway, free S3 gateway endpoint |
| Cluster | EKS 1.36, standard support only, API endpoint limited to one public IP (/32) |
| Nodes | Two on-demand t3.large, 40 GB encrypted gp3 each, IMDSv2 with hop limit 1 |
| Addons | VPC CNI, kube-proxy, CoreDNS, Pod Identity agent, EFS CSI driver, metrics-server, all pinned |
| Storage | Encrypted EFS for both ReadWriteMany claims, private S3 staging bucket |
| Images | Two ECR repositories with immutable, content-derived tags |

The [overlay](../charts/pathflow/values-aws.yaml) keeps Clinical Mode and ClusterIP Services. There is no load balancer or Ingress. Access is through kubectl port-forward. PostgreSQL and Redis run in the cluster on emptyDir volumes, so **job history is lost if either pod is replaced**. The database password is random and lives only in a Kubernetes Secret.

Model weights go from this machine to S3, then a seed job copies them to EFS. The job writes a marker only after every SHA-256 sum matches, and workers wait for that marker. Its role can read the staging bucket and nothing else. The upload is about 2.4 GB because the ONNX backend uses its local processor cache only when model.safetensors is also present.

Control plane logs and a customer-managed KMS key are off. Both can outlive a destroy and keep billing. Terraform state is local: keep infra/aws-eks/terraform.tfstate until teardown finishes.

## Cost

On-demand list prices for Mumbai, read from the AWS price list on 29 December 2026, before tax.

| Item | USD per hour |
|---|---:|
| EKS control plane | 0.1000 |
| 2 × t3.large at 0.0896 | 0.1792 |
| NAT gateway | 0.0560 |
| Public IPv4 address | 0.0050 |
| 80 GB gp3 at 0.0912/GB-month | 0.0100 |
| About 2.5 GB EFS at 0.33/GB-month | 0.0011 |
| **Total** | **0.35** |

That is $1.41 for 4 hours, $8.43 for 24 hours and about $253 if left running for 30 days. Sustained inference can add T3 burst charges of $0.05 per vCPU-hour, at most $0.20 per hour with all four vCPUs busy. NAT traffic ($0.056/GB), EFS throughput, S3 and ECR storage add small usage charges.

## Run it

```sh
scripts/setup_cloud_tools.sh
export PATH="$PWD/.tools/bin:$PATH"
aws login --profile pathflow
cp infra/aws-eks/terraform.tfvars.example infra/aws-eks/terraform.tfvars  # set account_id

scripts/eks_deploy.sh plan               # free
scripts/eks_deploy.sh apply --approved   # starts billing, applies the saved plan
scripts/eks_verify.sh                    # one full slide in Clinical Mode
scripts/eks_teardown.sh --approved       # destroys everything, then checks for leftovers
```

The scripts refuse the root user and any account other than the one in terraform.tfvars. If your public IP changes, apply stops and asks for a new plan. If a step after Terraform fails, fix it and run `scripts/eks_deploy.sh app`. `scripts/eks_teardown.sh --check` looks for leftovers at any time without changing anything.

## Checked in Phase A

- terraform init, fmt, validate and plan against the real account: 71 to add, 0 to change, 0 to destroy.
- Helm lint, plus rendered checks of the default (6), opt-in (8) and AWS (15) resources. The default rendering gains no resources.
- The seed script in its real image with a stubbed S3: it copies and verifies, skips a repeat run, and withholds the marker when a checksum is wrong.
- Both image builds, the four Python tests, and the leftover check against the account, which found nothing.

## Live results

One run on 29 December 2026, times in UTC. Raw output is in outputs/eks/20261229T185305Z/, which is git-ignored because it names the account.

| Time | Event |
|---|---|
| 18:38:09 | Deploy script started, including local image builds |
| 18:52:56 | Terraform, image push, artifact seeding and Helm rollout finished |
| 18:53:12 to 18:55:53 | Full slide queued and completed |
| 18:57:12 to 19:09:02 | One-minute pause, teardown and first leftover check |

The model files were uploaded to S3 by hand while the cluster was being created. The deploy script then found them in place, so running it alone takes longer.

### Cluster

```text
NAME                                          STATUS   VERSION               EXTERNAL-IP
ip-10-42-14-251.ap-south-1.compute.internal   Ready    v1.36.8-eks-5a71a98   <none>
ip-10-42-26-240.ap-south-1.compute.internal   Ready    v1.36.8-eks-5a71a98   <none>

NAME                                        READY   STATUS      RESTARTS   NODE
demo-pathflow-api-5d77f54568-cq26g          1/1     Running     0          ip-10-42-26-240
demo-pathflow-frontend-69cbf57944-q92vq     1/1     Running     0          ip-10-42-26-240
demo-pathflow-postgres-7fcdc7dc56-x8zp2     1/1     Running     0          ip-10-42-26-240
demo-pathflow-redis-cd74b7b6-j2pln          1/1     Running     0          ip-10-42-26-240
demo-pathflow-seed-1-qcgrl                  0/1     Completed   0          ip-10-42-26-240
demo-pathflow-worker-cpu-7976b6b5cf-dh8kf   1/1     Running     0          ip-10-42-14-251
demo-pathflow-worker-cpu-7976b6b5cf-kxx8k   1/1     Running     0          ip-10-42-26-240

NAME              STATUS   CAPACITY   ACCESS MODES   STORAGECLASS
pathflow-models   Bound    10Gi       RWX            demo-pathflow-efs
pathflow-slides   Bound    20Gi       RWX            demo-pathflow-efs
```

Some columns are omitted and node names are shortened in the pod list. The seed job read S3 through Pod Identity, matched all six checksums and finished in 68 seconds. Every Service was ClusterIP and there was no Ingress.

### Autoscaling

CPU use reached 89% of the worker's request against a 75% target, and the HPA scaled from 1 to 2 replicas during the run. The second worker started on the other node and was ready within 5 seconds. It stayed idle, because one slide is one task. **Extra workers help a queue of slides, not a single slide.** Several slides at once were not tested here.

### Full slide in Clinical Mode

| Measure | EKS t3.large | Local, four Step 6 runs |
|---|---:|---:|
| Tiles | 91 / 91 | 91 / 91 |
| Score | 0.555564489906183 | 0.555564489906183 |
| Embedding | 141.30 s | 27.66 to 31.68 s |
| Embedding per tile | 1.55 s | 0.30 to 0.35 s |
| Model load | 17.49 s | Not compared |
| Total worker time | 160.95 s | 28.44 to 41.35 s |

Embedding took about 4.5 to 5.1 times longer than on the laptop. A t3.large has one physical core, so ONNX Runtime uses one thread. This was a single run on a cold worker. The score is from the untrained demo head and has no diagnostic meaning.

- `max_tiles=64` and a backend override were each rejected with HTTP 400, as JSON and as multipart.
- Through the frontend port-forward, the `.dzi` returned HTTP 200 (2220 × 2967) and tile 12/3_4 returned HTTP 200 as a valid 256 × 256 JPEG.

### Teardown

```text
Destroy complete! Resources: 71 destroyed.

== Leftovers in ap-south-1
gone      EKS cluster
gone      EC2 instances
gone      EBS volumes
gone      NAT gateways
gone      Elastic IPs
gone      VPC
gone      EFS
gone      ECR
gone      S3
gone      Log groups
gone      Terraform state
```

A second sweep of the region without name or tag filters also counted zero clusters, NAT gateways, file systems, repositories, buckets, instances, volumes, snapshots, Elastic IPs, load balancers, network interfaces and non-default VPCs.

Creating the encrypted EFS volume made AWS add its default EFS key to the account. AWS manages that key, it has no monthly charge and it cannot be deleted.

At list prices, 31 minutes is about $0.18, plus small usage and burst charges. The actual bill was not available yet.

### Not tested

A browser session against the cluster, node or pod failure on EKS, several slides at once, and the GPU backend.
