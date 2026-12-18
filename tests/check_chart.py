"""Render upgrade-critical configurations. Requires helm and PyYAML."""
from pathlib import Path
import json
import subprocess
import yaml

CHART = Path(__file__).resolve().parents[1] / "fortiaigate"
REPO = "example.com/fortiaigate-v803"
INVENTORY = json.loads((CHART.parent / "docs/build6238-images.json").read_text())
TAGS = {image["image"]: image["tag"] for image in INVENTORY["images"]
        if image["image"] not in {"postgresql", "redis"}}

for mode in ("cpu", "shared", "dedicated", "device-disabled"):
    args = ["helm", "template", "fortiaigate", str(CHART), "--namespace", "fortiaigate"]
    settings = {
        "fortiaigate.image.repository": REPO,
        "fortiaigate.gpu.enabled": str(mode in {"shared", "dedicated"}).lower(),
        "fortiaigate.updateStrategy": "Recreate",
        "vllm.gpuAttach": "dedicated" if mode == "dedicated" else "shared",
        "fortiaigate.gpuWorkloadPlacement.nodeSelector.fortiaigate-role": "gpu",
        "fortiaigate.gpuWorkloadPlacement.tolerations[0].key": "fortiaigate-gpu",
        "fortiaigate.gpuWorkloadPlacement.tolerations[0].operator": "Equal",
        "fortiaigate.gpuWorkloadPlacement.tolerations[0].effect": "NoSchedule",
        "ingress.className": "alb",
        "tls.existingSecret": "external-tls",
        "tls.existingSecretChecksum": "rotation-checksum",
        "tls.internalExistingSecret": "internal-tls",
        "tls.internalExistingSecretChecksum": "internal-rotation-checksum",
        "postgresql.tls.certificatesSecret": "internal-tls",
        "redis.tls.existingSecret": "internal-tls",
        "storage.storageClass": "efs-sc",
    }
    if mode == "shared":
        settings["fabric.enabled"] = "true"
    if mode == "device-disabled":
        settings["llmGateway.env.refuseInvalidUtf8"] = "false"
        settings["llmGateway.env.batch.maxModels"] = "12"
        settings["guardrail.externalMetering.reporterEndpoints[0]"] = "external-engine:9109"
        settings["deviceAdapter.enabled"] = "false"
    for key, value in settings.items():
        args += ["--set", f"{key}={value}"]
    args += ["--set-string", "fortiaigate.gpuWorkloadPlacement.tolerations[0].value=true",
             "--set", r"ingress.annotations.alb\.ingress\.kubernetes\.io/scheme=internal"]
    docs = list(filter(None, yaml.safe_load_all(subprocess.check_output(args, text=True))))
    workloads = {d["metadata"]["name"]: d for d in docs if d["kind"] in ("Deployment", "StatefulSet", "DaemonSet")}
    assert not {"core", "language-scanner", "code-scanner", "inference-hooks"} & workloads.keys()
    assert workloads["license-manager"]["kind"] == "Deployment"
    for name, expected_env in {
        "api": {"FAIG_VLLM_DISABLED": "true" if mode in {"cpu", "device-disabled"} else None},
        "guardrail": {"GUARDRAIL_NO_GPU": "true" if mode == "cpu" else "false"},
        "llm-gateway": {
            "FAIG_REFUSE_INVALID_UTF8": "false" if mode == "device-disabled" else "true",
            "FAIG_BATCH_MAX_MODELS": "12" if mode == "device-disabled" else None,
        },
    }.items():
        pod = workloads[name]["spec"]["template"]["spec"]
        container = next(c for c in pod["containers"] if c["name"] == name)
        env = {item["name"]: item.get("value") for item in container["env"]}
        for key, expected in expected_env.items():
            assert env.get(key) == expected, (mode, name, key, env.get(key))
    images = set()
    for name, workload in workloads.items():
        pod = workload["spec"]["template"]["spec"]
        affinity = pod.get("affinity", {}).get("nodeAffinity", {})
        assert "requiredDuringSchedulingIgnoredDuringExecution" not in affinity, name
        for volume in pod.get("volumes", []):
            if volume["name"] == "tls-certs":
                expected_secret = "external-tls" if name == "webui" else "internal-tls"
                assert volume["secret"]["secretName"] == expected_secret, name
        for c in pod.get("containers", []) + pod.get("initContainers", []):
            if c["image"].startswith(REPO):
                images.add(c["image"])
    excluded = set()
    if mode in {"cpu", "device-disabled"}:
        excluded.update(("custom-triton", "vllm-server", "faig-models"))
    if mode != "shared":
        excluded.add("fabric")
    if mode == "device-disabled":
        excluded.add("device-adapter")
    expected = {f"{REPO}/{name}:{tag}" for name, tag in TAGS.items() if name not in excluded}
    assert images == expected, (mode, images ^ expected)
    gpu_names = {"triton-vllm-server"} if mode == "shared" else {"triton-server", "vllm-server"} if mode == "dedicated" else set()
    assert {n for n in workloads if n.startswith(("triton", "vllm"))} == gpu_names
    for name in gpu_names:
        pod = workloads[name]["spec"]["template"]["spec"]
        assert pod["nodeSelector"] == {"fortiaigate-role": "gpu"}
        assert pod["tolerations"][0]["value"] == "true"
        assert workloads[name]["spec"]["strategy"]["type"] == "Recreate"
        # Shared serving containers consume one card in total.
        gpu_count = sum(c.get("resources", {}).get("limits", {}).get("nvidia.com/gpu", 0) for c in pod["containers"])
        assert gpu_count == 1, (name, gpu_count)
    ingress = next(d for d in docs if d["kind"] == "Ingress")
    annotations = ingress["metadata"]["annotations"]
    assert annotations["alb.ingress.kubernetes.io/scheme"] == "internal"
    assert annotations["alb.ingress.kubernetes.io/target-type"] == "ip"
    assert annotations["alb.ingress.kubernetes.io/backend-protocol"] == "HTTPS"
    assert "TLS13" in annotations["alb.ingress.kubernetes.io/ssl-policy"]
    backends = {p["path"]: p["backend"]["service"] for p in ingress["spec"]["rules"][0]["http"]["paths"]}
    routes = {path: backend["name"] for path, backend in backends.items()}
    expected_routes = {
        "/api/v1/plugins/claude-code": "plugin-adapter-mcp",
        "/oauth": "auth",
        "/.well-known/oauth-authorization-server/oauth": "auth",
        "/.well-known/openid-configuration/oauth": "auth",
        "/api/auth/sso/oidc/callback": "auth",
        "/scim/v2": "auth",
        "/api/v1/scim": "auth",
        "/api/": "api",
        "/ui": "webui",
        "/ai": "llm-gateway",
        "/plugin": "plugin-adapter",
        "/mcp/gateways": "mcp-gateway",
        "/.well-known/oauth-protected-resource/mcp/gateways": "mcp-gateway",
        "/": "webui",
    }
    if mode != "device-disabled":
        expected_routes["/plugin/device"] = "device-adapter"
        assert list(routes).index("/plugin/device") < list(routes).index("/plugin")
        plugin_pod = workloads["plugin-adapter"]["spec"]["template"]["spec"]
        device = next(c for c in plugin_pod["containers"] if c["name"] == "device-adapter")
        assert device["readinessProbe"]["httpGet"]["scheme"] == "HTTPS"
        device_env = {e["name"]: e.get("value") for e in device["env"]}
        for name in ("FAIG_INTERNAL_TLS_CA_FILE", "POSTGRES_SSL_CA_CERTS", "REDIS_SSL_CA_CERTS"):
            assert device_env[name] == "/etc/internal-tls/ca.crt", name
        assert any(m["name"] == "tls-certs" and m["mountPath"] == "/etc/internal-tls"
                   for m in device["volumeMounts"])
        device_tls = next(v["secret"] for v in plugin_pod["volumes"] if v["name"] == "device-workload-tls")
        assert device_tls["secretName"] == "fortiaigate-auth-identity"
        assert {entry["key"] for entry in device_tls["items"]} == {"device-tls.crt", "device-tls.key", "device-ca.crt"}
    assert backends["/oauth"]["port"]["number"] == 9002
    assert backends["/scim/v2"]["port"]["number"] == 9444
    assert all(backend["port"]["number"] != 9000 for backend in backends.values())
    assert routes == expected_routes, (mode, routes)
    assert list(routes).index("/api/auth/sso/oidc/callback") < list(routes).index("/api/")
    assert sum(d["kind"] == "Ingress" for d in docs) == 1
    assert not any(d["kind"] == "Secret" and d["metadata"]["name"] in {"external-tls", "internal-tls"} for d in docs)
    assert any(d["kind"] == "Job" and d["metadata"]["name"].startswith("fortiaigate-auth-identity-") for d in docs)
    assert not any(d["kind"] == "Job" and d["metadata"]["name"] == "fortiaigate-schema-preflight" for d in docs)
    for name in ("fortiaigate-postgresql", "fortiaigate-redis-master"):
        volumes = workloads[name]["spec"]["template"]["spec"]["volumes"]
        assert any(v.get("persistentVolumeClaim", {}).get("claimName") == "fortiaigate-storage" for v in volumes)
    claim = next(d for d in docs if d["kind"] == "PersistentVolumeClaim" and d["metadata"]["name"] == "fortiaigate-storage")
    assert claim["spec"]["storageClassName"] == "efs-sc"

    # Offline upgrade renders need dummy passwords because Helm lookup has no cluster.
    args += ["--is-upgrade", "--set",
             "global.redis.password=render-only,postgresql.auth.password=render-only,postgresql.auth.postgresPassword=render-only"]
    upgrade = list(filter(None, yaml.safe_load_all(subprocess.check_output(args, text=True))))
    job = next(d for d in upgrade if d["kind"] == "Job" and d["metadata"]["name"] == "fortiaigate-schema-preflight")
    assert job["metadata"]["annotations"]["helm.sh/hook"] == "pre-upgrade"
    pod = job["spec"]["template"]["spec"]
    preflight = pod["containers"][0]
    assert preflight["image"] == f"{REPO}/api:{INVENTORY['release']}"
    assert {"name": "POSTGRES_SSL_CA_CERTS", "value": "/etc/internal-tls/ca.crt"} in preflight["env"]
    assert {"name": "postgres-tls", "mountPath": "/etc/internal-tls", "readOnly": True} in preflight["volumeMounts"]
    assert pod["volumes"][0]["secret"]["secretName"] == "internal-tls"
    print(f"{mode}: image, storage, GPU, ALB, Auth, managed devices and schema preflight renders passed")

# Check dedicated database claims and image overrides used by fresh EKS installs.
database_args = [
    "helm", "template", "fortiaigate", str(CHART), "--namespace", "fortiaigate",
    "--set", ",".join([
        f"fortiaigate.image.repository={REPO}",
        "tls.existingSecret=external-tls",
        "tls.internalExistingSecret=internal-tls",
        "postgresql.tls.certificatesSecret=internal-tls",
        "redis.tls.existingSecret=internal-tls",
        "vllm.gpuAttach=shared",
    ]),
]
image_tags = {image["image"]: image["tag"] for image in INVENTORY["images"]}
fortinet_overrides = [
    "-f", str(CHART / "values-fortinet-databases.yaml"),
    "--set", ",".join([
        "postgresql.image.registry=example.com",
        "postgresql.image.repository=fortiaigate-v803/postgresql",
        "postgresql.primary.persistence.storageClass=efs-postgresql-sc",
        "redis.image.registry=example.com",
        "redis.image.repository=fortiaigate-v803/redis",
        "redis.master.persistence.storageClass=efs-sc",
    ]),
]
rendered = list(filter(None, yaml.safe_load_all(
    subprocess.check_output(database_args + fortinet_overrides, text=True)
)))
statefulsets = {d["metadata"]["name"]: d for d in rendered if d["kind"] == "StatefulSet"}
for name, image, volume, storage_class, owner in (
    ("fortiaigate-postgresql", "postgresql", "fortinet-postgresql-data", "efs-postgresql-sc", 70),
    ("fortiaigate-redis-master", "redis", "fortinet-redis-data", "efs-sc", 1001),
):
    db = statefulsets[name]
    assert db["metadata"]["annotations"]["fortiaigate.com/database-profile"] == "fortinet", name
    claim, = db["spec"]["volumeClaimTemplates"]
    assert claim["metadata"]["name"] == volume, name
    assert claim["spec"]["storageClassName"] == storage_class, name
    pod = db["spec"]["template"]["spec"]
    assert pod["securityContext"]["fsGroup"] == owner, name
    assert pod["containers"][0]["image"] == f"{REPO}/{image}:{image_tags[image]}", name
postgres = statefulsets["fortiaigate-postgresql"]["spec"]["template"]["spec"]["containers"][0]
assert any("postgresql17-initialized" in arg for arg in postgres["args"])

previous = list(filter(None, yaml.safe_load_all(subprocess.check_output(
    database_args + ["--set", "fortiaigate.image.tag=V8.0.3-build0069"], text=True
))))
gpu = next(d for d in previous if d["kind"] == "Deployment" and d["metadata"]["name"] == "triton-vllm-server")
assert any(c["image"] == f"{REPO}/faig-models:0.0.6-s1"
           for c in gpu["spec"]["template"]["spec"]["initContainers"])
print("Build 6238 Fortinet dedicated database claims and build 0069 model fallback passed")

interim = list(filter(None, yaml.safe_load_all(subprocess.check_output([
    "helm", "template", "fortiaigate", str(CHART),
    "--set", f"fortiaigate.image.repository={REPO},fortiaigate.image.tag=V8.0.3-build0075",
    "--set", "fortiaigate.gpu.enabled=true,vllm.gpuAttach=shared,deviceAdapter.enabled=true",
    "--set", "fabric.enabled=true,fabric.service.type=ClusterIP",
], text=True))))
pods = {d["metadata"]["name"]: d["spec"]["template"]["spec"]
        for d in interim if d["kind"] == "Deployment"}
assert all(c["name"] != "device-adapter" for c in pods["plugin-adapter"]["containers"])
assert any(c["image"] == f"{REPO}/faig-models:0.1.0-s1"
           for c in pods["triton-vllm-server"]["initContainers"])
assert pods["auth"]["containers"][0]["startupProbe"]["httpGet"]["path"] == "/livez"
assert any(e["name"] == "DLP_MAX_INFLIGHT_WINDOWS" and e["value"] == "64"
           for e in pods["dlp-scanner"]["containers"][0]["env"])
assert pods["fabric"]["containers"][0]["image"] == f"{REPO}/fabric:V8.0.3-build0075"
assert next(d for d in interim if d["kind"] == "Service" and d["metadata"]["name"] == "fabric")["spec"]["type"] == "ClusterIP"
print("Build 0075 shared GPU, Auth, DLP and internal Fabric passed")
