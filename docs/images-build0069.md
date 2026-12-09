# Stage FortiAIGate 8.0.3 build 0069 images in ECR

The [build 0069 inventory](build0069-images.json) records the exact tags and verified config digests of all 18 Linux amd64 images, plus the vendor Helm archive SHA-256.

| Images | Tag |
|--------|-----|
| `action-guard`, `api`, `auth`, `device-adapter`, `fabric`, `guardrail`, `guardrail-scanner`, `license_manager`, `llm-gateway`, `logd`, `mcp-gateway`, `observability`, `plugin-adapter`, `plugin-adapter-mcp`, `webui` | `V8.0.3-build0069` |
| `custom-triton` | `25.11-onnx-trt-agt-rpt-s1` |
| `faig-models` | `0.0.6-s1` |
| `vllm-server` | `0.28.0-1-rpt-s1` |

The three inference images match build 6228 by tag and config digest. The separately distributed [Bitnami database images](images.md#database-images) keep their existing tags.

## Load and push

Run from the repository root with Bash, Docker, jq, and AWS CLI credentials for the destination account. Set `AWS_PROFILE` if you use a named AWS profile. Allow disk space for Docker to load the images, especially the inference archives.

```bash
BUILD_DIR="/path/to/v803-builds/interimbuilds/build0069" \
AWS_REGION="us-west-2" bash scripts/push-images-to-ecr.sh 0069
```

For CPU-only deployments, prefix the command with `CPU_ONLY=1` to omit the three inference images. The script reads the canonical `*-FORTINET.tar` filenames, so the duplicate action-guard download with `(1)` in its name can stay in the directory.

The script prints the destination registry and creates missing repositories under `fortiaigate-v803/<image>`. It verifies the config digest at each ECR tag, skips existing matches, and stops on a tag conflict. Rerun the same command to resume after a failed transfer.

Set the printed prefix and the application tag in your deployment tfvars. For an existing release, follow the [upgrade steps](deployment-guide.md#upgrading-an-existing-release).

```hcl
image_repository = "123456789012.dkr.ecr.us-west-2.amazonaws.com/fortiaigate-v803"
image_tag        = "V8.0.3-build0069"
```
