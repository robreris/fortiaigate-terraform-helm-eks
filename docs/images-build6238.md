# Stage FortiAIGate 8.0.3 build 6238 images in ECR

Use the Docker archives from `v803-builds/devbuilds/build6238`. The distribution
contains prebuilt Linux amd64 images. The ECR workflow loads and mirrors them
with their original tags. The [inventory](build6238-images.json) records the
vendor Helm archive SHA-256 and the image config digests verified locally.

All 20 archives were verified for the expected image name, tag, config digest,
and Linux amd64 platform. The script checks for every selected archive before
contacting AWS.

| ECR images | Tag |
|---|---|
| `action-guard`, `api`, `auth`, `device-adapter`, `fabric`, `guardrail`, `guardrail-scanner`, `license_manager`, `llm-gateway`, `logd`, `mcp-gateway`, `observability`, `plugin-adapter`, `plugin-adapter-mcp`, `webui` | `V8.0.3-build6238` |
| `custom-triton` | `25.11-onnx-trt-agt-rpt-s1` |
| `faig-models` | `0.0.7-s1` |
| `vllm-server` | `0.28.0-1-rpt-s1` |
| `postgresql`, `redis` | `V8.0.3-build6238-amd64` |

Triton and vLLM match build 0069 by tag and config digest. The model carrier
has a new tag. PostgreSQL and Redis load under
`localhost/fortinet/fortiaigate-postgresql` and `localhost/fortinet/fortiaigate-redis`
from the archives. The script mirrors them as `fortiaigate-v803/postgresql`
and `fortiaigate-v803/redis` in ECR.

## Load and push

Run from the repository root with Bash, Docker, jq, and AWS CLI credentials for
the destination account. Allow enough Docker storage for the inference images.
The three inference archives together take about 42 GiB before Docker loads them.

```bash
BUILD_DIR="../FortiAIGate-on-EKS/v803-builds/devbuilds/build6238" \
AWS_REGION="us-west-2" bash scripts/push-images-to-ecr.sh 6238
```

Set `AWS_PROFILE` for a named AWS profile. Set `CPU_ONLY=1` to omit the three
inference images and `DATABASE_PROFILE=bitnami` to omit the two Fortinet database
images if you are keeping Bitnami. The script skips an ECR tag with a matching
config digest and stops on a conflict. Rerun the same command to resume after an
interrupted transfer.

Set `image_repository` to the printed ECR prefix and set
`image_tag = "V8.0.3-build6238"` in your deployment tfvars. See the
[build 6238 deployment steps](deployment-guide.md#deploying-build-6238) for the
database choice and upgrade workflow.
