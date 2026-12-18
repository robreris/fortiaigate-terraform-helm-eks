# Deployment and operations

Start with the [README quickstart](../README.md#quickstart). This guide covers architecture, upgrades, configuration, and troubleshooting. For removal, follow the [teardown guide](teardown.md).

## Architecture

```
AWS
├── VPC (10.0.0.0/16)
│   ├── Private subnet/AZ  — EKS nodes, EFS mount targets
│   └── Public subnet/AZ   — NAT gateway, load balancers
├── EKS cluster
│   ├── App node group      — API, WebUI, LLM gateway, Guardrail, PostgreSQL, Redis, LogD
│   └── GPU node group      — Triton + vLLM inference (optional, g6e.2xlarge)
└── EFS filesystem          — shared application PVC and optional dedicated database PVCs
```

| Service | Role |
|---------|------|
| API | Control plane — REST API and OpenAPI endpoint |
| LLM gateway | Data plane — LLM proxy and policy enforcement |
| WebUI | Management UI |
| Triton + vLLM | DLP model inference and Natural Language policy evaluation |
| Guardrail | Dispatcher, DLP scanner, and policy guard |
| License Manager | Deployment with two replicas and leader election |
| LogD | Log aggregation daemon |
| PostgreSQL and Redis | Bundled subcharts with the Bitnami profile or optional Fortinet images on fresh installations of builds 6238 and 0075 |

## EKS version support

The module retains its Kubernetes `1.31` default for existing configurations.
AWS ended extended support for `1.31` on November 26, 2026. For a new cluster,
use `aws eks describe-cluster-versions` and the [AWS support calendar](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html)
to choose a supported version and set `cluster_version` in tfvars before the
first plan. Validate the chart, add-ons, node AMI, and GPU runtime for that
version. Choose `app_node_ami_type = "AL2023_x86_64_STANDARD"` for a new x86-64
application node group. The GPU group defaults to `AL2023_x86_64_NVIDIA`.
Changing the AMI type of an existing managed node group can replace it.

For an existing cluster, check the live version and upgrade through one minor
version at a time. Bring managed node groups up to the control plane version
before moving to the next minor and review add-on compatibility at each step.
[AWS upgrade procedure](https://docs.aws.amazon.com/eks/latest/userguide/update-cluster.html)

## Two-step bootstrap (first deploy)

The Helm and Kubernetes providers obtain credentials through `aws eks get-token`, but the cluster must already exist and authorize the caller before those providers can operate. Use the two stages in the [quickstart](../README.md#quickstart) for a new cluster. `kubectl get nodes` checks API access; merely obtaining an EKS token does not prove authorization.

This bootstrap is independent of licensing. The old node-bound license discovery/configuration workflow is gone; deployment licenses are uploaded in the WebUI after the application is deployed. Removing that license step does not remove the initial provider dependency on EKS. [HashiCorp's Kubernetes provider guidance](https://registry.terraform.io/providers/hashicorp/kubernetes/latest/docs) recommends separate apply operations for cluster creation and Kubernetes resources.

If stage 1 fails or nodes are not Ready, fix it before stage 2. If VPC creation was incomplete, re-run the VPC target using the same tfvars before retrying stage 1. Stage 2 can take longer than a few minutes while the large model images download and initialize; the application's Helm timeout is 20 minutes.

Subsequent configuration changes normally use a full `terraform plan` and `terraform apply` with the same variable file. Targeting is reserved for this bootstrap and the [staged teardown](teardown.md). A healthy EKS bootstrap does not establish application readiness or validate the full teardown; verify each stage separately.

## Deploying build 6238

[Stage the complete build 6238 image set](images-build6238.md). For a new
release, follow the README quickstart and set:

```hcl
image_tag        = "V8.0.3-build6238"
database_profile = "fortinet"
```

The Fortinet profile creates separate claims for PostgreSQL and Redis using
the existing EFS filesystem. PostgreSQL uses a dedicated access-point storage
class with UID/GID 70. Redis uses a dedicated claim on `efs-sc`. For a new
release using the Bitnami images, leave `database_profile = "bitnami"` and
follow the [Bitnami image instructions](images.md#database-images).

For an existing Bitnami release, keep `database_profile = "bitnami"` and follow
the upgrade steps below. The chart rejects changing the database profile of a
live StatefulSet. Plan any move to Fortinet databases as a separate migration
into a fresh release with new claims and a validated backup/restore procedure.

Build 6238 selects model carrier `0.0.7-s1`. The chart also exposes
`fortiaigate.blockedHistory`, `fabric.maxStreams`, `vllm.kvCacheDtype`, and
`license_manager.fdsEnv` in [chart values](../fortiaigate/values.yaml).
If you previously set `license_manager.fdsHost` or
`llmGateway.env.batch.chargeRefusalLimit`, remove those overrides for build
6238. On EKS the vLLM cache dtype defaults to `auto`. Set `fp8` after
validating the selected GPU and workload.

## Interim build 0075

For a fresh installation, stage the application images, `faig-models:0.1.0-s1`,
`postgresql:V8.0.3-build0075-amd64` and `redis:V8.0.3-build0075-amd64` under
the same ECR prefix. Set `image_tag = "V8.0.3-build0075"` and
`database_profile = "fortinet"`. Terraform overrides the 6238 chart defaults.
Both database pods use UID/GID 1001 and separate new claims on `efs-sc`.
Keep the Terraform-managed internal TLS secret and GPU placement settings.
Do not reuse build 6238 PostgreSQL claims or change profiles in place.

For an existing 8.0.3 Bitnami release, stage the 0075 application images and `faig-models:0.1.0-s1` separately. The bundled push script does not accept 0075. Set `image_tag = "V8.0.3-build0075"` and retain `database_profile = "bitnami"`. This build omits Client Security and the managed-device route even if previously enabled.

To stage Fabric internally, publish the matching `fabric` image and include a YAML file in `extra_values_files` with the following settings.

```yaml
fabric:
  enabled: true
  service:
    type: ClusterIP
    port: 8443
```

An external FortiGate will need a separate TCP path that preserves client TLS through to the Fabric pod.

When Fabric is enabled on a fresh installation, finish Web UI setup while
Terraform waits for Helm. In another terminal, check the Ingress address
with `kubectl -n fortiaigate get ingress` and verify that the test hostname
points to the current ALB. Complete the initial organization setup as soon
as HTTPS is available. Fabric reports `no_single_organization` until the API
publishes an organization snapshot. Check `kubectl -n fortiaigate logs deploy/fabric`
if readiness still fails. With multiple published organizations, configure
`FABRIC_ORG_ID` for the intended organization.

## Upgrading an existing release

Use `v803` and keep the existing release name, namespace, and state backend. The `main` branch deploys 8.0.2 build 0055.

1. Back up PostgreSQL, Redis, EFS, Helm values, and the application Secrets, especially the master key, internal token, and Auth identity. Rehearse the upgrade against a restored copy before upgrading a production release.
2. Stage the [build 0069 images](images-build0069.md) or the [build 6238 images](images-build6238.md). Set `image_tag` to the staged application tag and `image_repository` to your ECR prefix ending in `/fortiaigate-v803`. Preserve the database profile already in use. For either ALB exposure mode, set the same-region ACM ARN for `ingress_host` and allow the chart's TLS 1.3 listener policy. Update prior HTTP-only listener overrides. [Ingress and TLS](ingress-and-tls.md)
3. Review `extra_values_files` against the [chart values](../fortiaigate/values.yaml). If you previously enabled `inferenceHooks`, remove that override and account for the retired endpoint in any integration using it. Build 6220 also retires the MCP stdio runner. Provider timeouts and TLS verification, MCP server TLS verification, and guardrail scan limits are now set in the console. Auth is always deployed.
4. Run a full `terraform plan` with the same tfvars and confirm that the VPC, EKS, node groups, EFS, and Kubernetes TLS Secret names are retained. Expect application and PostgreSQL rollouts. A first upgrade from 8.0.2 can also reissue the internal certificate to cover new service names.
5. Apply after reviewing the plan. The Helm pre-upgrade job checks PostgreSQL before Helm changes release workloads. If it fails, check `kubectl -n <namespace> logs job/fortiaigate-schema-preflight`. If it reports a required schema bridge, obtain the supported migration procedure from Fortinet before retrying.
6. Verify WebUI login, API and gateway access, healthy ALB targets, and a policy-enforced LLM request. Verify OAuth and SCIM if configured. On GPU deployments, check both inference engines.

Build 6220 adds the managed-device endpoint at `/plugin/device`. A fresh install provisions the device workload identity with Auth. An existing Auth bundle that lacks the device identity keeps its existing key material, and managed devices use the organization device key without user sign-in. To enable user sign-in on such an upgrade, configure `deviceAdapter.workloadTlsSecretName` with a workload certificate from the existing Auth issuer for `spiffe://faig/deployment/device-adapter`. Set `deviceAdapter.enabled: false` to omit the sidecar and route.

Build 6228 rejects malformed UTF-8 in gateway and Batch API requests by default. The chart exposes `llmGateway.env.refuseInvalidUtf8` and optional RBAC Batch limits under `llmGateway.env.batch`. The [chart values](../fortiaigate/values.yaml) list the available limits.

## License management

FortiAIGate uses deployment licenses stored in PostgreSQL. After deployment, sign in to the WebUI and upload the license. Automation can use the authenticated admin API (`POST /api/v1/admin/licenses`). The license manager runs as a two-replica Deployment.

Remove the old node-keyed `licenses` map from your tfvars. The deprecated variable accepts only an empty map; Terraform no longer creates a license ConfigMap or pins services to licensed nodes. Do not discover node IDs or add license material to Terraform configuration. Uploading or renewing a license does not require Terraform or Helm changes. The initial EKS bootstrap described above is a separate infrastructure dependency.

## GPU support

Disabled by default. Set `gpu_enabled = true` to add a single `g6e.2xlarge` node on the `AL2023_x86_64_NVIDIA` AMI, tainted `fortiaigate-gpu=true:NoSchedule`. Triton and vLLM share its GPU in one pod (`triton-vllm-server`). Application nodes retain the `m7i.4xlarge` default.

To use a `g5.2xlarge`, configure only your deployment tfvars:

```hcl
gpu_enabled            = true
gpu_node_instance_type = "g5.2xlarge"
gpu_tuning_profile     = "auto"
```

`auto` selects the maintained reference chart's shared A10G settings for G5 instances. Other instance families retain the vendor defaults. Set `gpu_tuning_profile = "g5"` to explicitly select those settings, or `"chart"` to disable automatic tuning. CPU-only deployments omit GPU tuning entirely.

| G5 setting | Triton | vLLM |
|------------|--------|------|
| Host RAM request | 12 GiB | 8 GiB |
| Host RAM limit | 25 GiB | 24 GiB |
| Model instances / API processes | 1 | 1 |
| Maximum batch / concurrent sequences | 16 | 64 |
| GPU budget | Shares the remaining GPU memory | 80% |

The combined 20 GiB memory request fits a G5 node. Limits permit model startup to use more memory and exceed the node's total RAM when added together; simultaneous peaks can still exhaust the node. Validate model startup and inference under your workload, checking for `OOMKilled`, CUDA memory errors, and insufficient KV cache. Retaining the existing instance type avoids replacing its node group.

Optional overrides also live in tfvars; omitted fields inherit their profile/chart defaults:

```hcl
gpu_tuning = {
  triton_memory_request = "12Gi"
  triton_memory_limit   = "25Gi"
  vllm_memory_request   = "8Gi"
  vllm_memory_limit     = "24Gi"
  vllm_max_num_seqs     = 32
}
```

`gpu_tuning` also supports `triton_dlp_instances_per_gpu`, `triton_dlp_max_batch_size`, `vllm_api_server_count`, `vllm_gpu_memory_utilization`, and `vllm_max_model_len`. Memory quantities must use positive whole `Mi` or `Gi` units. When changing context length, review the policy scanner's chunk/rule lengths together with it, as described in the chart values. `extra_values_files` remains optional for advanced chart settings. Merge precedence is profile defaults → extra values files → explicit `gpu_tuning` fields → mandatory placement/database/ingress/TLS → Helm `set` values.

If you used the earlier `values-g5.yaml`, remove its entry from `extra_values_files` and set `gpu_tuning_profile = "auto"`. Keep any unrelated files. The old overlay's 6 GiB Triton limit caused startup OOM kills; the reference settings restore its 25 GiB limit.

Terraform also installs the [NVIDIA Kubernetes device plugin](https://github.com/NVIDIA/k8s-device-plugin) as a Helm release in `kube-system` with matching tolerations — no manual setup needed. Without the device plugin, Triton pods stay `Pending` with `Insufficient nvidia.com/gpu`.

The supplied chart requires the NVIDIA container runtime as the GPU node's default runtime for shared mode, including support for `NVIDIA_VISIBLE_DEVICES` on containers without a GPU request. Check the GPU probe and both serving containers become healthy. With `gpu_enabled = false`, Natural Language (POLICY) detectors fail closed; remove those detectors from active policies when running without inference.

Verify after deploy:

```bash
kubectl describe node -l fortiaigate-role=gpu | grep -A10 "Capacity:"
# Expect: nvidia.com/gpu: 1
```

## Ingress options

| Class | Use when | ACM cert? | Route 53? |
|-------|----------|-----------|-----------|
| `nginx` | nginx-ingress-controller already in the cluster | No | Optional |
| `alb` (`internal = true`) | All traffic enters via VPN/Direct Connect/Transit Gateway/FortiGate | Required, same region as `aws_region` | Private DNS for the certificate hostname |
| `alb` (`internal = false`) | Public internet | Required, same region as `aws_region` | DNS for the certificate hostname |

The AWS Load Balancer Controller is installed automatically when `ingress_class = "alb"` and `aws_load_balancer_controller_enabled = true` (the default). Set `aws_load_balancer_controller_enabled = false` if a controller is already managed elsewhere.

See [internal/external ingress and TLS](ingress-and-tls.md) for ACM listeners, supplied web certificates, internal database trust, DNS, and verification. `internal` controls exposure and rejects conflicting scheme annotations.

All three services share the same listener via path-based routing:

| Caller | Path | Backend |
|--------|------|---------|
| Browser / FortiGate integration | `/ui` | webui (port 3000) |
| Chatbot → API | `/api/` | api (port 8000) |
| Chatbot → LLM gateway | `/ai` | llm-gateway (port 8080) |

The Ingress also routes `/` to WebUI, but use `/ui` as the console entry point; routing to WebUI does not guarantee a root redirect. See [`examples/`](../examples) for annotation blocks for each scenario.

## Advanced: extra values files

For configuration not exposed as Terraform variables, pass additional Helm values files:

```hcl
extra_values_files = ["/path/to/my-overlay.yaml"]
```

Files merge left-to-right before the built-in `set {}` blocks, so Terraform variables take precedence over values files.

## Troubleshooting

**`Unauthorized` on first apply** — Confirm the intended AWS identity, EKS access permissions, and `kubectl get nodes` access. For a new cluster, complete the [initial EKS bootstrap](#two-step-bootstrap-first-deploy) before applying Helm/Kubernetes resources. This is independent of application licensing.

**Node groups stuck in `Creating` for 20+ minutes** — Check the node group health and its Auto Scaling group activity history. Repeated `InsufficientInstanceCapacity` errors indicate AWS cannot currently supply the requested instance type in the selected Availability Zones; the group retries until capacity becomes available. If instances launch but cannot register, inspect NAT gateways and private subnet routes. If the VPC is partial, re-run the VPC bootstrap with the same tfvars before retrying EKS.

The VPC creates public/private subnets in every available standard AZ in `aws_region`. GPU placement checks instance-type offerings across those zones and includes every supported private subnet, excluding zones where the selected instance type is not offered. Offerings are not a live capacity check; Auto Scaling chooses among these subnets when launching. The cluster and application nodes retain the original first three AZs. Additional subnets share the existing single NAT gateway; a full apply also creates their EFS mount targets.

**`InvalidSubnet.Conflict` for `10.0.48.0/20`** — This range contains the existing public subnets. The corrected allocation puts private subnet index 3 in `10.0.96.0/20`, preserving all other subnet CIDRs, including those already created during a partial expansion. Use the corrected code and review a fresh bootstrap plan; do not delete the public subnets or destroy the VPC to retry.

When expanding an existing deployment from three AZs, keep the original subnet indexes and CIDRs. Review a bootstrap plan using the same profile, backend, and tfvars as deployment before applying: expect additional subnets/networking and replacement of the GPU node group, not replacement of the cluster, original subnets, application node group, or EFS filesystem. If interrupting a capacity-stalled apply, press Ctrl-C once and wait for Terraform to exit before planning again. AWS creation can continue after interruption; reconcile any resource missing from state before retrying. Complete the bootstrap and then the full apply as described above.

**ALB has target groups but no listeners** — The `CreateListener` call failed AWS-side validation. The most frequent cause is an ACM certificate ARN in the wrong region; ACM is regional and doesn't replicate. Check `kubectl describe ingress -n fortiaigate fortiaigate-ingress` for the exact error, then issue a cert in the same region as `aws_region` and update `alb.ingress.kubernetes.io/certificate-arn`.

**Pods stuck in `Pending`** — Check node capacity and EFS mount status:

```bash
kubectl describe pod <pod-name> -n fortiaigate
kubectl get pvc -n fortiaigate
kubectl get pods -n kube-system | grep efs
```

**`Insufficient memory` for `triton-vllm-server`** — Vendor chart defaults request 36 GiB of host RAM (12 GiB + 24 GiB), so a 32 GiB `g5.2xlarge` cannot schedule them. Keep `gpu_tuning_profile = "auto"` to use the [G5 defaults](#gpu-support), and inspect explicit overrides or extra values files if requests still exceed node capacity. Review a full plan before applying; changing instance type replaces the GPU node group. Successful scheduling still requires live model-startup verification.

**PostgreSQL `certificate authentication failed`** — PostgreSQL compares the client certificate CN with the database username. Apply the current TLS configuration, which issues a separate internal certificate with CN matching `postgresql.auth.username`, and the updated license-manager template with explicit database certificate paths. Use the same backend and tfvars, review the full plan, then apply. Internal certificate checksums roll database servers and clients; allow those rollouts to finish before verifying API, gateway, and license-manager readiness. Back up existing application data before the rollout. No database or EFS deletion is needed. See [certificate behavior](ingress-and-tls.md#web-and-internal-certificates).

**License manager not starting** — Check its Deployment logs and PostgreSQL connectivity, including client certificate errors above. Licenses are uploaded through the admin API, rather than node-mounted files.
