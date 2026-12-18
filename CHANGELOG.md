# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Support interim build 0075 with Bitnami databases or fresh Fortinet database claims on EFS (UID/GID 1001), model carrier 0.1.0-s1, updated Auth probes and DLP concurrency, and no managed-device adapter.

- Expose the application node AMI type in tfvars so fresh x86-64 deployments can select the EKS-optimized AL2023 image explicitly.

- Add FortiAIGate 8.0.3 dev build 6238 Helm and Terraform support, its [ECR staging guide](docs/images-build6238.md), and an optional Fortinet database profile for new releases. Default Terraform, Helm, and ECR staging to build 6238. Keep Bitnami as the database default for existing releases.
- Port build 6238 model carrier selection, blocked-history controls, Auth startup probe, Fabric stream limits, action-approval settings, and FortiGuard environment selection.

- Verified FortiAIGate 8.0.3 build 0069 image inventory and [ECR staging instructions](docs/images-build0069.md).

- Add the build 6220 image inventory and [ECR staging instructions](docs/images-build6220.md), including CPU-only staging.

- Verified FortiAIGate 8.0.3 build 6207 image inventory and [ECR staging instructions](docs/images-build6207.md) with a Bash upload script for all 18 supplied Docker archives.

- Read-only VPC teardown checks for load balancers, target groups and network interfaces, a VPC ID output, and recovery guidance for subnet/internet gateway dependency errors. Require AWS load balancer cleanup verification before removing controllers in the documented workflow.
- Apache-2.0 LICENSE and NOTICE files, contribution guidance, security policy, and project roadmap.
- Runnable examples for nginx, internal ALB, and internet-facing ALB deployments.
- Guides for remote state, image mirroring, Route 53, ingress/TLS, deployment operations, and staged teardown.
- A generated [Terraform reference](docs/terraform-reference.md), maintained through terraform-docs and pre-commit.
- Automatic G5 inference defaults and validated `gpu_tuning` overrides in tfvars: 12/8 GiB Triton/vLLM memory requests and 25/24 GiB limits. Explicit tuning and advanced Helm overlays remain supported.
- Separate generated web/internal TLS certificates, supplied PEM web certificates, independent ACM frontend HTTPS, CA outputs, and a local UI proxy.
- Build0055 chart/archive fingerprints and exact image tags in the [image inventory](docs/images.md).
- CI formatting, Terraform validation, TFLint, Helm lint, chart/GPU/ingress render checks, mocked Terraform validation tests, and real certificate checks.

### Changed

- Default Terraform, Helm, and the ECR staging script to FortiAIGate 8.0.3 build 0069.

- Default to FortiAIGate 8.0.3 build 6228 and add its verified image inventory and [ECR staging instructions](docs/images-build6228.md). Port the gateway UTF-8 and RBAC Batch settings, the CPU-only metering flag, and the API's bundled vLLM status flag.

- Port FortiAIGate 8.0.3 build 6220 with unified Auth routing, managed-device support, and the new model image. Public and internal ALBs require ACM HTTPS and a TLS 1.3 listener policy. The port retains the existing EFS claim, EKS GPU placement, and Terraform-managed TLS Secrets.

- Port the FortiAIGate 8.0.3 build 6207 chart on `v803`, including Auth, new application workloads, and database preflight. Keep the existing EFS claim, EKS GPU placement, Terraform-managed TLS Secrets, and ALB, and use the `fortiaigate-v803` ECR prefix in deployment examples.

- Reserve `10.0.48.0/20` for public subnets when expanding AZ coverage. Assign private subnet index 3 to `10.0.96.0/20`, preserving original subnets and private subnets already created at indexes 4 and 5 during a partial expansion.
- Create subnets in every available regional Availability Zone and allow GPU nodes in every zone offering the selected instance type. Preserve the original cluster/application subnet selection; expanding GPU placement replaces the GPU node group.
- Keep the AWS Load Balancer Controller and EFS CSI addon available until application namespace deletion completes. Split namespace/controller teardown stages and document read-only diagnosis of namespace finalizers during an active destroy.
- Upgrade the locally maintained chart and application image defaults from 8.0.0 to FortiAIGate 8.0.2 build0055. Preserve EKS placement, EFS, TLS, and ingress adaptations. The vendor chart and pinned GPU image versions are unchanged from build0054.
- Default GPU nodes to `g6e.2xlarge` with the AL2023 NVIDIA AMI. Co-locate Triton and vLLM on one GPU and use `Recreate` rollouts; G5 examples select automatic A10G tuning.
- Replace node-bound license ConfigMaps and affinity with deployment licensing in PostgreSQL. Upload licenses through the WebUI or authenticated admin API; reject non-empty legacy `licenses` maps.
- Route the console at `/ui`, management API at `/api/`, and LLM gateway at `/ai`.
- Fix PostgreSQL certificate authentication with an internal certificate CN matching the database username and explicit license-manager database certificate paths/mounts. Retain Terraform resource addresses and independent web/internal rotation checksums.
- Enforce internal/public ALB exposure, configure ACM independently, avoid unintended certificate discovery, and use per-Service health-check paths.
- Document the Terraform 1.9 minimum, first-deploy EKS bootstrap, normal full applies for later updates, EFS data deletion, access-point cleanup, and master-key backups.
- Condense the README to the quickstart and teardown overview; preserve detailed operations and generated reference in linked docs.
- Refresh roadmap, security/TLS guidance, development checks, account/backend selection, and DNS examples for the current branch. Correct EKS support dates and remove obsolete licensing and workload claims.
- Track `.terraform.lock.hcl` for reproducible provider selections.

### Removed

- Build 6220 retires the standalone inference-hooks workload and the MCP stdio runner.

- `TODO.txt` and `CLAUDE.md`; use `ROADMAP.md`, `AGENTS.md`, and `docs/technical-notes.md`.
- Duplicate Unreleased sections and superseded intermediate upgrade descriptions.
