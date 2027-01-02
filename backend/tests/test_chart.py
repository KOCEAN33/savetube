"""The Helm chart, tested at its rendered output and at its contract with the code."""

import copy
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from lightkube.resources.batch_v1 import CronJob

from savetube.config import Settings
from savetube.k8s import RECORDER_CONTAINER, recorder_job

CHART = Path(__file__).parents[2] / "charts" / "savetube"
IMAGE = "harbor.lab.hiriri.com/savetube/savetube:abc123"

VALUES = {
    "image": {"repository": "harbor.lab.hiriri.com/savetube/savetube", "tag": "abc123"},
    "publicUrl": "https://savetube.lab.hiriri.com",
    "oidc": {"clientId": "391734900258046999", "requiredGroup": "savetube-admin"},
    "archive": {"existingClaim": "savetube-archive"},
    "cookies": {"existingSecret": "savetube-cookies"},
}


def helm_template(values: dict, release: str = "savetube") -> subprocess.CompletedProcess:
    helm = shutil.which("helm") or pytest.fail("helm is not installed")
    return subprocess.run(
        [helm, "template", release, str(CHART), "--namespace", "savetube-prod", "-f", "-"],
        input=yaml.safe_dump(values),
        capture_output=True,
        text=True,
    )


def render(values: dict = VALUES, release: str = "savetube") -> list[dict]:
    out = helm_template(values, release)
    assert out.returncode == 0, out.stderr
    return [d for d in yaml.safe_load_all(out.stdout) if d]


def one(docs: list[dict], kind: str, name: str) -> dict:
    found = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]
    assert len(found) == 1, f"{kind}/{name}: {len(found)} found"
    return found[0]


def pod_spec(obj: dict) -> dict:
    if obj["kind"] == "CronJob":
        return obj["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    return obj["spec"]["template"]["spec"]


def workloads(docs: list[dict]) -> dict[str, dict]:
    return {
        "web": one(docs, "Deployment", "savetube-web"),
        "scheduler": one(docs, "Deployment", "savetube-scheduler"),
        "worker": one(docs, "Deployment", "savetube-worker"),
        "recorder": one(docs, "CronJob", "savetube-recorder"),
    }


# Anchor 1: one image everywhere, a suspended recorder template, and the PO token
# sidecar on loopback in every pod that runs yt-dlp.
def test_every_role_runs_the_one_image_and_yt_dlp_pods_carry_the_sidecar():
    w = workloads(render())
    for role, obj in w.items():
        spec = pod_spec(obj)
        app = [c for c in spec["containers"] if c["name"] != "pot-provider"]
        assert [c["image"] for c in app] == [IMAGE], role

    assert w["recorder"]["spec"]["suspend"] is True

    for role in ("scheduler", "worker", "recorder"):
        sidecars = [
            c for c in pod_spec(w[role]).get("initContainers", []) if c["name"] == "pot-provider"
        ]
        assert len(sidecars) == 1, role
        assert sidecars[0]["restartPolicy"] == "Always", role
        assert sidecars[0]["args"] == ["--host", "127.0.0.1"], role
    web_init = pod_spec(w["web"]).get("initContainers", [])
    assert [c["name"] for c in web_init] == []


# Anchor 2: the rendered template goes through the scheduler's own code.
def test_rendered_cronjob_makes_a_recorder_job():
    cj = CronJob.from_dict(one(render(), "CronJob", "savetube-recorder"))
    job = recorder_job(cj, 42, "dQw4w9WgXcQ", ["--job-id=42"]).to_dict()

    assert job["metadata"]["name"] == "savetube-recorder-42"
    spec = job["spec"]["template"]["spec"]
    (recorder,) = [c for c in spec["containers"] if c["name"] == RECORDER_CONTAINER]
    assert recorder["image"] == IMAGE
    assert recorder["args"] == ["record", "--job-id=42"]
    assert "pot-provider" in [c["name"] for c in spec["initContainers"]]

    volumes = {v["name"]: v for v in spec["volumes"]}
    mounts = {m["mountPath"]: m for m in recorder["volumeMounts"]}
    archive = volumes[mounts["/archive"]["name"]]
    assert archive["persistentVolumeClaim"]["claimName"] == "savetube-archive"

    env = {e["name"]: e for e in recorder["env"]}
    cookie_mount = mounts[env["SAVETUBE_COOKIES_DIR"]["value"]]
    assert cookie_mount.get("readOnly") is True
    # The whole Secret: each key is a profile.
    assert volumes[cookie_mount["name"]]["secret"] == {"secretName": "savetube-cookies"}


# Every yt-dlp pod reads the profiles. The internet-facing web pod never mounts them.
def test_only_the_yt_dlp_pods_mount_the_cookie_profiles():
    def cookie_parts(spec):
        env = [e["name"] for c in spec["containers"] for e in c.get("env", [])]
        mounts = [m["mountPath"] for c in spec["containers"] for m in c.get("volumeMounts", [])]
        secrets = [v["secret"] for v in spec["volumes"] if "secret" in v]
        return env, mounts, secrets

    for role, obj in workloads(render()).items():
        env, mounts, secrets = cookie_parts(pod_spec(obj))
        if role == "web":
            assert "SAVETUBE_COOKIES_DIR" not in env
            assert "/secrets/cookies" not in mounts
            assert {"secretName": "savetube-cookies"} not in secrets
            continue
        spec = pod_spec(obj)
        (c,) = [c for c in spec["containers"] if c["name"] in (role, RECORDER_CONTAINER)]
        values = {e["name"]: e.get("value") for e in c["env"]}
        mount = {m["mountPath"]: m for m in c["volumeMounts"]}[values["SAVETUBE_COOKIES_DIR"]]
        assert mount["readOnly"] is True, role
        volumes = {v["name"]: v for v in spec["volumes"]}
        # The whole Secret: each key is a profile.
        assert volumes[mount["name"]]["secret"] == {"secretName": "savetube-cookies"}, role

    without = render(VALUES | {"cookies": {"existingSecret": ""}})
    for role, obj in workloads(without).items():
        env, mounts, _ = cookie_parts(pod_spec(obj))
        assert "SAVETUBE_COOKIES_DIR" not in env and "/secrets/cookies" not in mounts, role


# Anchor 3: least privilege and a single migrator.
def test_only_the_scheduler_writes_to_the_api_server():
    docs = render()
    role = one(docs, "Role", "savetube-scheduler")
    assert role["rules"] == [
        {"apiGroups": ["batch"], "resources": ["cronjobs"], "verbs": ["get"]},
        {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": ["create", "list"]},
    ]
    binding = one(docs, "RoleBinding", "savetube-scheduler")
    assert binding["roleRef"] == {
        "apiGroup": "rbac.authorization.k8s.io",
        "kind": "Role",
        "name": "savetube-scheduler",
    }
    scheduler_spec = pod_spec(one(docs, "Deployment", "savetube-scheduler"))
    assert binding["subjects"] == [
        {
            "kind": "ServiceAccount",
            "name": scheduler_spec["serviceAccountName"],
            "namespace": "savetube-prod",
        }
    ]
    w = workloads(docs)
    for role_name in ("worker", "recorder"):
        assert pod_spec(w[role_name])["automountServiceAccountToken"] is False, role_name


def test_web_reads_pods_and_jobs_only():
    docs = render()
    role = one(docs, "Role", "savetube-web")
    assert role["rules"] == [
        {"apiGroups": [""], "resources": ["pods"], "verbs": ["get", "list"]},
        {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": ["get", "list"]},
    ]
    binding = one(docs, "RoleBinding", "savetube-web")
    assert binding["roleRef"] == {
        "apiGroup": "rbac.authorization.k8s.io",
        "kind": "Role",
        "name": "savetube-web",
    }
    spec = pod_spec(one(docs, "Deployment", "savetube-web"))
    assert binding["subjects"] == [
        {"kind": "ServiceAccount", "name": spec["serviceAccountName"], "namespace": "savetube-prod"}
    ]
    one(docs, "ServiceAccount", spec["serviceAccountName"])
    assert spec.get("automountServiceAccountToken", True) is True
    (web,) = spec["containers"]
    env = {e["name"]: e for e in web["env"]}
    assert env["SAVETUBE_NAMESPACE"]["valueFrom"] == {
        "fieldRef": {"fieldPath": "metadata.namespace"}
    }


def test_scheduler_is_a_single_migrating_replica():
    scheduler = one(render(), "Deployment", "savetube-scheduler")
    assert scheduler["spec"]["replicas"] == 1
    assert scheduler["spec"]["strategy"] == {"type": "Recreate"}
    init = {c["name"]: c for c in pod_spec(scheduler)["initContainers"]}
    assert init["migrate"]["image"] == IMAGE
    assert init["migrate"]["args"] == ["migrate"]


def test_worker_and_scheduler_carry_a_liveness_probe_on_the_health_port():
    """The probe reaches the server each process runs on its asyncio loop."""
    w = workloads(render())
    for role in ("worker", "scheduler"):
        (c,) = [c for c in pod_spec(w[role])["containers"] if c["name"] == role]
        ports = {p["name"]: p["containerPort"] for p in c["ports"]}
        assert ports["health"] == Settings.model_fields["health_port"].default, role
        probe = c["livenessProbe"]
        assert probe["httpGet"] == {"path": "/healthz", "port": "health"}, role
        assert probe["initialDelaySeconds"] <= 15, role


def test_web_probes_reach_healthz_on_the_serving_port():
    (web,) = pod_spec(one(render(), "Deployment", "savetube-web"))["containers"]
    healthz = {"path": "/healthz", "port": "http"}
    assert web["readinessProbe"]["httpGet"] == healthz
    # Five minutes to start, then a minute of failures before a restart.
    assert web["startupProbe"] == {
        "httpGet": healthz,
        "periodSeconds": 2,
        "timeoutSeconds": 2,
        "failureThreshold": 150,
    }
    assert web["livenessProbe"] == {
        "httpGet": healthz,
        "periodSeconds": 10,
        "timeoutSeconds": 5,
        "failureThreshold": 6,
    }


def test_shutdown_deadlines():
    w = workloads(render())
    web = pod_spec(w["web"])
    assert web["containers"][0]["lifecycle"] == {"preStop": {"sleep": {"seconds": 5}}}
    # The deadline counts from the preStop hook, so 30 seconds are left after its 5.
    assert web["terminationGracePeriodSeconds"] == 35
    assert pod_spec(w["scheduler"])["terminationGracePeriodSeconds"] == 30


# Contract with Settings: every variable the chart sets is one the code reads,
# and the scheduler looks for the CronJob the chart actually renders.
def test_chart_env_names_are_settings_fields():
    fields = {f"SAVETUBE_{name.upper()}" for name in Settings.model_fields}
    for role, obj in workloads(render()).items():
        spec = pod_spec(obj)
        for c in spec["containers"] + spec.get("initContainers", []):
            for e in c.get("env", []):
                if e["name"].startswith("SAVETUBE_"):
                    assert e["name"] in fields, f"{role}/{c['name']}: {e['name']}"


@pytest.mark.parametrize("release", ["savetube", "other"])
def test_scheduler_names_the_rendered_cronjob(release):
    docs = render(release=release)
    (cronjob,) = [d for d in docs if d["kind"] == "CronJob"]
    (scheduler,) = [
        d
        for d in docs
        if d["kind"] == "Deployment" and d["metadata"]["name"].endswith("-scheduler")
    ]
    (app,) = [c for c in pod_spec(scheduler)["containers"] if c["name"] == "scheduler"]
    env = {e["name"]: e for e in app["env"]}
    assert env["SAVETUBE_RECORDER_CRONJOB"]["value"] == cronjob["metadata"]["name"]
    assert env["SAVETUBE_NAMESPACE"]["valueFrom"] == {
        "fieldRef": {"fieldPath": "metadata.namespace"}
    }


@pytest.mark.parametrize("release", ["savetube", "other"])
def test_web_reaches_the_scheduler_api_through_its_cluster_ip_service(release):
    docs = render(release=release)
    by_name = {(d["kind"], d["metadata"]["name"]): d for d in docs}

    def deployment(role):
        (found,) = [d for (k, n), d in by_name.items() if k == "Deployment" and n.endswith(role)]
        return found

    (app,) = pod_spec(deployment("-web"))["containers"]
    url = {e["name"]: e.get("value") for e in app["env"]}["SAVETUBE_SCHEDULER_URL"]
    host, port = url.removeprefix("http://").split(":")
    service = by_name["Service", host]
    assert service["spec"]["type"] == "ClusterIP"
    (served,) = [p for p in service["spec"]["ports"] if p["port"] == int(port)]
    scheduler = deployment("-scheduler")
    assert service["spec"]["selector"] == scheduler["spec"]["selector"]["matchLabels"]
    (c,) = [c for c in pod_spec(scheduler)["containers"] if c["name"] == "scheduler"]
    ports = {p["name"]: p["containerPort"] for p in c["ports"]}
    assert ports[served["targetPort"]] == Settings.model_fields["scheduler_api_port"].default


@pytest.mark.parametrize("release", ["savetube", "other"])
def test_only_the_web_reaches_the_scheduler_api(release):
    docs = render(release=release)
    by_name = {(d["kind"], d["metadata"]["name"]): d for d in docs}

    def deployment(role):
        (found,) = [d for (k, n), d in by_name.items() if k == "Deployment" and n.endswith(role)]
        return found

    (policy,) = [d for d in docs if d["kind"] == "NetworkPolicy"]
    scheduler, web = deployment("-scheduler"), deployment("-web")
    spec = policy["spec"]
    assert spec["podSelector"]["matchLabels"] == scheduler["spec"]["selector"]["matchLabels"]
    assert spec["policyTypes"] == ["Ingress"]
    (c,) = [c for c in pod_spec(scheduler)["containers"] if c["name"] == "scheduler"]
    # Every port the scheduler serves has a rule, so the policy blocks none by omission.
    open_to = {}
    for rule in spec["ingress"]:
        for port in rule["ports"]:
            open_to[port["port"]] = rule.get("from")
    assert set(open_to) == {p["name"] for p in c["ports"]}
    web_pods = {"podSelector": {"matchLabels": web["spec"]["selector"]["matchLabels"]}}
    assert open_to["api"] == [web_pods]
    assert all(peers is None for name, peers in open_to.items() if name != "api")


def test_oidc_values_reach_web():
    web = one(render(), "Deployment", "savetube-web")
    (app,) = pod_spec(web)["containers"]
    env = {e["name"]: e.get("value") for e in app["env"]}
    assert env["SAVETUBE_OIDC_CLIENT_ID"] == "391734900258046999"
    assert env["SAVETUBE_OIDC_REQUIRED_GROUP"] == "savetube-admin"
    assert env["SAVETUBE_PUBLIC_URL"] == "https://savetube.lab.hiriri.com"


def test_an_empty_required_group_fails_the_render_unless_any_user_is_allowed_outright():
    out = helm_template(VALUES | {"oidc": {"clientId": "391734900258046999"}})
    assert out.returncode != 0
    assert "oidc.requiredGroup" in out.stderr and "oidc.allowAnyUser" in out.stderr

    w = workloads(
        render(VALUES | {"oidc": {"clientId": "391734900258046999", "allowAnyUser": True}})
    )
    (web,) = pod_spec(w["web"])["containers"]
    env = {e["name"]: e.get("value") for e in web["env"]}
    assert env["SAVETUBE_OIDC_ALLOW_ANY_USER"] == "true"
    assert "oidc_allow_any_user" in Settings.model_fields
    assert "SAVETUBE_OIDC_REQUIRED_GROUP" not in env
    for role in ("scheduler", "worker", "recorder"):
        names = [e["name"] for c in pod_spec(w[role])["containers"] for e in c.get("env", [])]
        assert "SAVETUBE_OIDC_ALLOW_ANY_USER" not in names, role


def test_a_blank_required_group_counts_as_empty():
    out = helm_template(VALUES | {"oidc": {"clientId": "391734900258046999", "requiredGroup": " "}})
    assert out.returncode != 0
    assert "oidc.requiredGroup" in out.stderr and "oidc.allowAnyUser" in out.stderr

    values = VALUES | {
        "oidc": {"clientId": "391734900258046999", "requiredGroup": " ", "allowAnyUser": True}
    }
    (web,) = pod_spec(one(render(values), "Deployment", "savetube-web"))["containers"]
    env = {e["name"]: e.get("value") for e in web["env"]}
    assert env["SAVETUBE_OIDC_ALLOW_ANY_USER"] == "true"
    assert "SAVETUBE_OIDC_REQUIRED_GROUP" not in env


def test_a_required_group_renders_no_any_user_switch():
    (web,) = pod_spec(one(render(), "Deployment", "savetube-web"))["containers"]
    assert "SAVETUBE_OIDC_ALLOW_ANY_USER" not in [e["name"] for e in web["env"]]


# Expected shape from homelab-platform's Kubernetes deploy guide: every
# Gateway API default written out, or Argo CD reads OutOfSync forever.
def test_httproute_writes_gateway_defaults_out():
    values = {
        **VALUES,
        "httpRoute": {
            "enabled": True,
            "hostnames": ["savetube.lab.hiriri.com"],
            "parentRefs": [{"name": "homelab", "namespace": "gateway", "sectionName": "https"}],
        },
    }
    route = one(render(values), "HTTPRoute", "savetube")
    assert route["apiVersion"] == "gateway.networking.k8s.io/v1"
    assert route["spec"] == {
        "parentRefs": [
            {
                "group": "gateway.networking.k8s.io",
                "kind": "Gateway",
                "name": "homelab",
                "namespace": "gateway",
                "sectionName": "https",
            }
        ],
        "hostnames": ["savetube.lab.hiriri.com"],
        "rules": [
            {
                "matches": [{"path": {"type": "PathPrefix", "value": "/"}}],
                "backendRefs": [
                    {
                        "group": "",
                        "kind": "Service",
                        "name": "savetube-web",
                        "port": 80,
                        "weight": 1,
                    }
                ],
            }
        ],
    }


def test_no_httproute_unless_enabled():
    assert [d for d in render() if d["kind"] == "HTTPRoute"] == []


def test_every_savetube_container_takes_the_log_level():
    docs = render({**VALUES, "logLevel": "debug"})
    for role, obj in workloads(docs).items():
        spec = pod_spec(obj)
        for c in spec["containers"] + spec.get("initContainers", []):
            if c["image"] != IMAGE:
                continue
            env = {e["name"]: e.get("value") for e in c.get("env", [])}
            assert env.get("SAVETUBE_LOG_LEVEL") == "debug", f"{role}/{c['name']}"
    web = pod_spec(workloads(render())["web"])["containers"][0]
    assert {e["name"]: e.get("value") for e in web["env"]}["SAVETUBE_LOG_LEVEL"] == "info"


# The web pod serves stored files for playback, and never writes the archive.
def test_web_mounts_the_archive_read_only_at_its_archive_root():
    spec = pod_spec(one(render(), "Deployment", "savetube-web"))
    (web,) = spec["containers"]
    env = {e["name"]: e.get("value") for e in web["env"]}
    root = env["SAVETUBE_ARCHIVE_ROOT"]
    mount = {m["mountPath"]: m for m in web["volumeMounts"]}[root]
    assert mount["readOnly"] is True
    claim = {v["name"]: v for v in spec["volumes"]}[mount["name"]]["persistentVolumeClaim"]
    assert claim == {"claimName": "savetube-archive", "readOnly": True}


def test_staging_mounts_in_every_pod_that_downloads_or_moves():
    w = workloads(render({**VALUES, "staging": {"existingClaim": "savetube-staging"}}))
    for role in ("worker", "scheduler", "recorder"):
        spec = pod_spec(w[role])
        volumes = {v["name"]: v for v in spec["volumes"]}
        assert volumes["staging"]["persistentVolumeClaim"] == {"claimName": "savetube-staging"}
        [app] = [c for c in spec["containers"] if c["name"] == role]
        assert {"name": "staging", "mountPath": "/staging"} in app["volumeMounts"], role
        assert {"name": "SAVETUBE_STAGING_ROOT", "value": "/staging"} in app["env"], role
        # A new volume's root belongs to root: the kubelet hands it to the pod's group.
        assert spec["securityContext"]["fsGroup"] == 1000, role
        assert spec["securityContext"]["fsGroupChangePolicy"] == "OnRootMismatch", role
    assert "staging" not in {v["name"] for v in pod_spec(w["web"])["volumes"]}


# PodSecurity restricted, which savetube-prod enforces: no container runs as root or adds a
# capability, so every pod admits.
def test_no_container_runs_as_root_or_adds_a_capability():
    docs = render({**VALUES, "staging": {"existingClaim": "savetube-staging"}})
    for role, obj in workloads(docs).items():
        spec = pod_spec(obj)
        pod = spec["securityContext"]
        assert pod["runAsNonRoot"] is True and pod["runAsUser"] != 0, role
        for c in spec["containers"] + spec.get("initContainers", []):
            sc = c.get("securityContext", {})
            assert sc.get("runAsNonRoot", True) is True, f"{role}/{c['name']}"
            assert sc.get("runAsUser", pod["runAsUser"]) != 0, f"{role}/{c['name']}"
            assert sc["allowPrivilegeEscalation"] is False, f"{role}/{c['name']}"
            assert sc["capabilities"] == {"drop": ["ALL"]}, f"{role}/{c['name']}"


def test_no_staging_claim_renders_no_staging():
    for role, obj in workloads(render()).items():
        spec = pod_spec(obj)
        assert "staging" not in {v["name"] for v in spec.get("volumes", [])}, role
        assert "staging-owner" not in {c["name"] for c in spec.get("initContainers", [])}, role


def database_refs(docs: list[dict]) -> dict[str, dict]:
    """Each savetube process's SAVETUBE_DATABASE_URL secretKeyRef, by process."""
    w = workloads(docs)
    containers = {
        "migrate": pod_spec(w["scheduler"])["initContainers"],
        "web": pod_spec(w["web"])["containers"],
        "scheduler": pod_spec(w["scheduler"])["containers"],
        "worker": pod_spec(w["worker"])["containers"],
        "recorder": pod_spec(w["recorder"])["containers"],
    }
    refs = {}
    for name, found in containers.items():
        (c,) = [c for c in found if c["name"] == name]
        env = {e["name"]: e for e in c["env"]}
        refs[name] = env["SAVETUBE_DATABASE_URL"]["valueFrom"]["secretKeyRef"]
    return refs


def test_every_process_reads_the_one_database_secret_by_default():
    refs = database_refs(render())
    assert refs == dict.fromkeys(
        ["migrate", "web", "scheduler", "worker", "recorder"], {"name": "savetube-db", "key": "url"}
    )


@pytest.mark.parametrize("process", ["migrate", "web", "scheduler", "worker", "recorder"])
def test_a_process_can_take_its_own_database_secret(process):
    values = VALUES | {
        "database": {process: {"existingSecret": f"savetube-db-{process}", "key": "uri"}}
    }
    refs = database_refs(render(values))
    assert refs.pop(process) == {"name": f"savetube-db-{process}", "key": "uri"}
    assert all(ref == {"name": "savetube-db", "key": "url"} for ref in refs.values()), refs


def job_guard(docs: list[dict]) -> dict[str, list[str]]:
    data = one(docs, "ConfigMap", "job-guard")["data"]
    for value in data.values():
        assert " " not in value
    return {k: v.split(",") if v else [] for k, v in data.items()}


def recorder_template_needs(docs: list[dict]) -> dict[str, set[str]]:
    """What the recorder CronJob's pod template uses, read from the rendered pod spec."""
    spec = pod_spec(one(docs, "CronJob", "savetube-recorder"))
    containers = spec["containers"] + spec.get("initContainers", [])
    secrets, config_maps = set(), set()
    for v in spec.get("volumes", []):
        if "secret" in v:
            secrets.add(v["secret"]["secretName"])
        if "configMap" in v:
            config_maps.add(v["configMap"]["name"])
    for c in containers:
        for e in c.get("env", []):
            ref = e.get("valueFrom", {})
            if "secretKeyRef" in ref:
                secrets.add(ref["secretKeyRef"]["name"])
            if "configMapKeyRef" in ref:
                config_maps.add(ref["configMapKeyRef"]["name"])
        for source in c.get("envFrom", []):
            if "secretRef" in source:
                secrets.add(source["secretRef"]["name"])
            if "configMapRef" in source:
                config_maps.add(source["configMapRef"]["name"])
    return {
        "images": {c["image"] for c in containers},
        "persistentVolumeClaims": {
            v["persistentVolumeClaim"]["claimName"]
            for v in spec.get("volumes", [])
            if "persistentVolumeClaim" in v
        },
        "secrets": secrets,
        "configMaps": config_maps,
    }


@pytest.mark.parametrize(
    "values",
    [
        VALUES,
        VALUES | {"cookies": {"existingSecret": ""}},
        VALUES | {"database": {"recorder": {"existingSecret": "savetube-db-recorder"}}},
        VALUES | {"potProvider": {"image": {"repository": "harbor.lab/pot", "tag": "9.9.9"}}},
        VALUES | {"staging": {"existingClaim": "savetube-staging"}},
    ],
    ids=["cookies", "no-cookies", "own-recorder-secret", "other-sidecar", "staging"],
)
def test_job_guard_allows_exactly_what_the_recorder_template_uses(values):
    docs = render(values)
    guard = job_guard(docs)
    needs = recorder_template_needs(docs)
    for key, used in needs.items():
        assert set(guard[key]) == used, key
    recorder = pod_spec(one(docs, "CronJob", "savetube-recorder"))
    assert guard["serviceAccount"] == [recorder.get("serviceAccountName", "default")]
    scheduler = pod_spec(one(docs, "Deployment", "savetube-scheduler"))
    assert guard["creators"] == [scheduler["serviceAccountName"]]


def test_job_guard_names_the_live_shape_in_production_terms():
    guard = job_guard(render())
    assert guard == {
        "creators": ["savetube-scheduler"],
        "serviceAccount": ["default"],
        "images": [IMAGE, "brainicism/bgutil-ytdlp-pot-provider:2.0.2"],
        "persistentVolumeClaims": ["savetube-archive"],
        "secrets": ["savetube-db", "savetube-cookies"],
        "configMaps": [],
    }


# The fixed rules of the platform's `job-guard` admission policy, which every
# scheduler-made Job meets.
@pytest.mark.parametrize("cookies", ["savetube-cookies", ""])
def test_recorder_job_meets_the_job_guard_fixed_rules(cookies):
    docs = render(VALUES | {"cookies": {"existingSecret": cookies}})
    cj = CronJob.from_dict(one(docs, "CronJob", "savetube-recorder"))
    spec = recorder_job(cj, 42, "dQw4w9WgXcQ", ["--job-id=42"]).to_dict()["spec"]["template"][
        "spec"
    ]

    assert spec["automountServiceAccountToken"] is False
    assert "ephemeralContainers" not in spec
    for v in spec["volumes"]:
        (source,) = set(v) - {"name"}
        assert source in {"persistentVolumeClaim", "secret", "configMap", "emptyDir"}, v
    for host in ("hostNetwork", "hostPID", "hostIPC"):
        assert not spec.get(host), host
    pod = spec.get("securityContext", {})
    for c in spec["containers"] + spec.get("initContainers", []):
        sc = c.get("securityContext", {})
        assert all(not p.get("hostPort") for p in c.get("ports", [])), c["name"]
        assert not sc.get("privileged"), c["name"]
        assert sc.get("allowPrivilegeEscalation") is False, c["name"]
        assert not sc.get("capabilities", {}).get("add"), c["name"]
        assert sc.get("runAsNonRoot", pod.get("runAsNonRoot")) is True, c["name"]
        assert sc.get("runAsUser", pod.get("runAsUser")) != 0, c["name"]


def reloaded_secrets(obj: dict) -> set[str]:
    return set(obj["metadata"]["annotations"]["secret.reloader.stakater.com/reload"].split(","))


# Reloader restarts a Deployment when a Secret its env or volumes read changes.
def test_each_deployment_restarts_on_the_secrets_it_reads():
    values = {
        **VALUES,
        "imagePullSecrets": [{"name": "ghcr-pull"}],
        "discord": {"existingSecret": "savetube-discord"},
        "oidc": {**VALUES["oidc"], "clientSecret": {"existingSecret": "savetube-oidc"}},
    }
    w = workloads(render(values))
    assert reloaded_secrets(w["web"]) == {"savetube-db", "savetube-oidc", "savetube-session"}
    assert reloaded_secrets(w["worker"]) == {"savetube-db", "savetube-cookies"}
    assert reloaded_secrets(w["scheduler"]) == {
        "savetube-db",
        "savetube-cookies",
        "savetube-discord",
    }


def test_reload_lists_each_process_database_secret():
    database = {p: {"existingSecret": f"savetube-db-{p}"} for p in ("migrate", "web", "worker")}
    w = workloads(render({**VALUES, "database": database, "cookies": {"existingSecret": ""}}))
    assert reloaded_secrets(w["web"]) == {"savetube-db-web", "savetube-session"}
    assert reloaded_secrets(w["worker"]) == {"savetube-db-worker"}
    # The scheduler pod also runs the migrate init container; scheduler falls back.
    assert reloaded_secrets(w["scheduler"]) == {"savetube-db-migrate", "savetube-db"}


# The recorder logs its cgroup's peak memory as it exits, and keeps savetube's exit status
# so the Job's retries still follow a failed recording.
def test_recorder_logs_its_peak_memory_and_keeps_the_exit_status(tmp_path):
    cj = CronJob.from_dict(one(render(), "CronJob", "savetube-recorder"))
    spec = recorder_job(cj, 42, "dQw4w9WgXcQ", ["--job-id=42"]).to_dict()["spec"]["template"][
        "spec"
    ]
    (recorder,) = [c for c in spec["containers"] if c["name"] == RECORDER_CONTAINER]
    fake = tmp_path / "savetube"
    fake.write_text('#!/bin/sh\necho "savetube $*"\nexit 3\n')
    fake.chmod(0o755)
    out = subprocess.run(
        [*recorder["command"], *recorder["args"]],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert out.returncode == 3
    lines = out.stdout.splitlines()
    assert lines[0] == "savetube record --job-id=42"
    assert lines[-1].startswith("memory.peak=")


# Kubernetes owns the shape of these, or the user picks the keys.
FREE_FORM = {("podSecurityContext",), ("workloadLabels",)}


def value_objects(values: dict, path: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    """The path of every object in the chart's values that has a fixed set of keys."""
    nested = [
        found
        for key, value in values.items()
        if isinstance(value, dict) and (*path, key) not in FREE_FORM
        for found in value_objects(value, (*path, key))
    ]
    return [path, *nested]


DEFAULTS = yaml.safe_load((CHART / "values.yaml").read_text())


@pytest.mark.parametrize("path", value_objects(DEFAULTS), ids=lambda p: ".".join(p) or "root")
def test_a_misspelled_value_fails_the_render(path):
    values = copy.deepcopy(VALUES)
    target = values
    for key in path:
        target = target.setdefault(key, {})
    target["mispelled"] = "x"
    out = helm_template(values)
    assert out.returncode != 0
    assert "mispelled" in out.stderr


# Without a sectionName the route also answers on the Gateway's clear-text listener.
@pytest.mark.parametrize("field", ["namespace", "sectionName"])
def test_an_incomplete_gateway_reference_fails_the_render(field):
    ref = {"name": "homelab", "namespace": "gateway", "sectionName": "https"}
    del ref[field]
    out = helm_template(VALUES | {"httpRoute": {"enabled": True, "parentRefs": [ref]}})
    assert out.returncode != 0
    assert field in out.stderr


def test_resources_and_workload_labels_reach_their_objects():
    resources = {
        "requests": {"cpu": "100m", "memory": "768Mi"},
        "limits": {"memory": "2176Mi"},
    }
    roles = ("web", "worker", "scheduler", "recorder")
    values = {
        **VALUES,
        **{role: {"resources": resources} for role in (*roles, "potProvider")},
        "workloadLabels": {"hiriri.com/stoppable": "true"},
    }
    for role, obj in workloads(render(values)).items():
        assert obj["metadata"]["labels"]["hiriri.com/stoppable"] == "true", role
        spec = pod_spec(obj)
        containers = {c["name"]: c for c in spec["containers"] + spec.get("initContainers", [])}
        assert containers[role]["resources"] == resources, role
        if role != "web":
            assert containers["pot-provider"]["resources"] == resources, role
