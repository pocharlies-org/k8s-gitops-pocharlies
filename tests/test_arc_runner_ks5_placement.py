from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNNER_IMAGE = "ghcr.io/actions/actions-runner:2.337.0@sha256:e5496277be5d09bc968b3d64911b74e219ac4a3f2edce956a3ecf9271bea1ef4"
# INFRA-1419 (2026-11-16): runner oficial + el entorno del CI horneado (apt del
# Dockerfile del dashboard, playwright y chromium). Solo en los tres scale sets
# que atienden `runs-on: arc-k8s`; openclaw y hermes siguen con la
# imagen oficial 2.337.0. La construye build-ci-runner.yml de dgx-infra. INFRA-2050:
# mientras no haya ci-runner nueva, esta constante es la oficial 2.339.1, que
# tambien usan skills-eval, llm-cache y manifestguard.
CI_RUNNER_IMAGE = "ghcr.io/actions/actions-runner:2.339.1@sha256:c42d2486c3e48af611257202bf1616cceaa916d5b56d5a1c84a5a138d206e84f"
DIND_IMAGE = "docker.io/library/docker:29.7.1-dind@sha256:e8faad5a8dc5279dff929afc5449f2791736912fff9f99351d742db2fad01b4c"


class ArcRunnerKs5PlacementTest(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = (ROOT / "infra/arc.yaml").read_text()
        self.openclaw_values = self.manifest.split("name: arc-openclaw", 1)[1].split("---", 1)[0]
        self.shared_values = self.manifest.split("name: arc-k8s", 1)[1]

    def test_shared_runner_is_pinned_to_the_cpu_pool(self) -> None:
        """arc-k8s va al pool CPU dedicado (INFRA-960, 2026-10-28).

        nodeSelector workload=cpu y nodeAffinity required que excluye los
        control planes: ks5-cp-* no llevan taint y los 16 runners los
        saturaban (115-120 % de CPU), dejando los jobs de skirmshop-labels
        fuera de su timeout de 15 min. 2026-11-15: atlantic sale de este scale
        set (required NotIn por hostname; sus 4 plazas son arc-k8s-atlantic,
        ver tests/test_arc_k8s_atlantic.py). 2026-11-16 (INFRA-1397): sauvage
        tampoco entra (test_shared_pool_does_not_tolerate_edge): el unico nodo
        elegible es x86.
        """
        runner_values = self.shared_values.split("runnerScaleSetName: arc-k8s", 1)[1]
        runner_values = runner_values.split("tolerations:", 1)[0]

        self.assertIn("kubernetes.io/arch: amd64", runner_values)
        self.assertIn("workload: cpu", runner_values)
        self.assertIn("preferredDuringSchedulingIgnoredDuringExecution:", runner_values)
        self.assertIn("requiredDuringSchedulingIgnoredDuringExecution:", runner_values)
        self.assertIn("node-role.kubernetes.io/control-plane", runner_values)
        self.assertIn("operator: DoesNotExist", runner_values)
        self.assertNotIn("key: node-pool", runner_values)
        self.assertNotIn("values: [ks5-nvme]", runner_values)
        self.assertIn("operator: NotIn", runner_values)
        self.assertIn("values: [atlantic]", runner_values)
        # sauvage: ni preferido ni destino (INFRA-1397, 2026-11-16)
        self.assertNotIn("values: [sauvage]", runner_values)
        # sin nodeAffinity preferida (un `preference:` es un termino de nodo; el
        # podAntiAffinity usa podAffinityTerm)
        self.assertNotIn("preference:", runner_values)
        # el hostname va en nodeAffinity, nunca fijado en el nodeSelector
        self.assertNotIn("kubernetes.io/hostname:", runner_values)

    def test_openclaw_prefers_ks5_without_hard_pinning_or_edge(self) -> None:
        """arc-openclaw (SC-2019): KS5 preferido, sin required que fije el pool
        (desborda a ubuntu en vez de quedar Pending) y sin toleration de edge
        (sauvage, md3 saturado).

        SC-6076 (2026-11-19): el required que existía era Ninguno y dos runners
        de este pool cayeron en ks5-cp-3 (3,4-3,9 cores por pod), saturando el
        nodo del plano de control + Postgres compartido (NodeSystemSaturation,
        incidente NODE-20064). Se añade el mismo candado que arc-k8s (INFRA-960):
        required SOLO excluye control-plane; ks5 sigue preferido y ubuntu sigue
        siendo destino de desborde (el required no menciona node-pool).
        """
        self.assertIn("preferredDuringSchedulingIgnoredDuringExecution:", self.openclaw_values)
        self.assertIn("values: [ks5-nvme]", self.openclaw_values)
        required = self.openclaw_values.split(
            "requiredDuringSchedulingIgnoredDuringExecution:", 1
        )[1].split("preferredDuring", 1)[0]
        self.assertIn("node-role.kubernetes.io/control-plane", required)
        self.assertIn("operator: DoesNotExist", required)
        # el required no fija pool: ubuntu (sin etiqueta node-pool) sigue elegible
        self.assertNotIn("node-pool", required)
        self.assertNotIn("values: [edge]", self.openclaw_values)
        self.assertNotIn("value: edge", self.openclaw_values)
        self.assertNotIn("key: role", self.openclaw_values)

    def test_shared_pool_does_not_tolerate_edge(self) -> None:
        """arc-k8s NO tolera role=edge, y por eso no aterriza en sauvage.

        22-09: md3 al 100 %, escribir 200 MB no termino en 120 s (0,34 s en
        ks5-cp-1). 24-09: se probo como desborde con nodeAffinity preferida y
        el scheduler le mando 4 runners de golpe, que se quedaron en
        CreateContainerError ("context deadline exceeded") ocupando 4 plazas.
        Es una toleration y no una nodeAffinity a proposito: asi vale para
        cualquier nodo edge futuro.
        2026-11-15 se devolvio (media de 7 dias de md3: 21-29 % de utilizacion,
        iowait 1 %) y fallo igual: 24 arranques en frio a la vez llevaron md3
        de ~30 % a 100 % y el iowait de 1 % a 26-31 % en 10 min;
        init-dind-externals tardo mas de 7 min. La media de 7 dias midio el
        nodo sin runners. 2026-11-16 (INFRA-1397) se quita otra vez.
        """
        runner_tolerations = self.shared_values.split("tolerations:", 1)[1]
        runner_tolerations = runner_tolerations.split("initContainers:", 1)[0]
        self.assertNotIn("value: edge", runner_tolerations)
        self.assertNotIn("key: role", runner_tolerations)
        # la del x86 (pool=dev, PreferNoSchedule) SI se conserva: ese nodo va bien
        self.assertIn("key: pool", runner_tolerations)

    def test_runner_pool_is_6_shared_plus_0_atlantic_plus_11_sauvage(self) -> None:
        """17 plazas (INFRA-1996, 2026-12-24): 6 en arc-k8s (solo x86, min 6,
        para los trabajos pesados), 0 en arc-k8s-atlantic y 11 en
        arc-k8s-sauvage (min 0; volumenes en RAM, INFRA-1906). Ver los
        comentarios en infra/arc.yaml."""
        shared, rest = self.shared_values.split("name: arc-k8s-atlantic", 1)
        atlantic, rest = rest.split("name: arc-k8s-sauvage", 1)
        sauvage = rest.split("name: arc-skills-eval", 1)[0]
        # Anclados al fin de linea: "maxRunners: 32" contiene "maxRunners: 3",
        # y un assert de subcadena a secas se auto-contradice con dos digitos.
        self.assertIn("maxRunners: 6\n", shared)
        self.assertIn("minRunners: 6\n", shared)
        self.assertIn("maxRunners: 0\n", atlantic)
        self.assertIn("minRunners: 0\n", atlantic)
        self.assertIn("maxRunners: 11\n", sauvage)
        self.assertIn("minRunners: 0\n", sauvage)
        for stale in ("maxRunners: 32", "maxRunners: 24", "maxRunners: 21", "maxRunners: 16", "maxRunners: 15", "maxRunners: 14", "maxRunners: 12", "maxRunners: 8", "maxRunners: 4", "maxRunners: 3"):
            self.assertNotIn(f"{stale}\n", shared)
        # atlantic y sauvage ya no tienen sus topes de la primera version (8)
        self.assertNotIn("maxRunners: 8\n", atlantic)
        self.assertNotIn("maxRunners: 4\n", atlantic)
        self.assertNotIn("maxRunners: 8\n", sauvage)
        self.assertNotIn("maxRunners: 3\n", sauvage)

    def test_openclaw_has_dedicated_runner_pool(self) -> None:
        self.assertIn("https://github.com/pocharlies-org/k8s-openclaw-qwen36-pocharlies", self.openclaw_values)
        self.assertIn("maxRunners: 2", self.openclaw_values)
        self.assertIn("runnerScaleSetName: arc-openclaw", self.openclaw_values)
        self.assertIn("key: node-pool", self.openclaw_values)

    def test_openclaw_runner_is_unprivileged_and_dind_free(self) -> None:
        self.assertNotIn("containerMode:", self.openclaw_values)
        self.assertNotIn("name: dind", self.openclaw_values)
        self.assertNotIn("privileged: true", self.openclaw_values)
        self.assertIn(f"image: {RUNNER_IMAGE}", self.openclaw_values)
        self.assertIn("imagePullPolicy: IfNotPresent", self.openclaw_values)

    def test_all_runner_and_dind_images_are_digest_pinned(self) -> None:
        # 2026-10-29 security · SC-3635: anade arc-skills-eval (runner +
        # init-dind-externals comparten imagen de runner, dind la suya).
        # 2026-11-03 devops · INFRA-334: +1 runner image y +1 IfNotPresent — el
        # sidecar warm-pr-agent de arc-k8s reutiliza la imagen de runner (trae
        # el CLI de docker); sigue sin anadir imagen de dind nueva.
        # 2026-11-11 security · SC-5371: +1 runner image y +1 IfNotPresent — pool
        # arc-hermes (despliegue de Hermes desde ARC), misma imagen fijada.
        # 2026-11-15 dani: +3 runner image, +1 dind image y +4 IfNotPresent —
        # el scale set arc-k8s-atlantic repite el template de arc-k8s (init
        # externals, dind, warm-pr-agent, runner), mismas imagenes fijadas.
        # 2026-11-16 dani: +3 runner image, +1 dind image y +4 IfNotPresent —
        # el scale set arc-k8s-sauvage repite el mismo template (INFRA-1397).
        # 2026-11-16 · INFRA-1419: -3 runner image — el contenedor `runner` de
        # arc-k8s, arc-k8s-atlantic y arc-k8s-sauvage pasa a la imagen con el
        # entorno del CI. Init (externals), dind y el sidecar warm-pr-agent no
        # cambian: no instalan nada.
        # 2026-11-16 devops · INFRA-1407: +1 runner image y +1 IfNotPresent — pool
        # arc-manifestguard (guard de manifiestos), misma imagen fijada (RUNNER_IMAGE
        # oficial, sin entorno del CI), sin dind.
        # 2026-12-19 security · INFRA-1814: +1 runner image y +1 IfNotPresent — pool
        # arc-llm-cache (calentamiento de digest en nvidia-dgx), misma imagen fijada,
        # sin dind.
        # 2026-12-22 dani · INFRA-1906: -1 runner image y -1 IfNotPresent — sauvage
        # monta externals como volumen de imagen en vez de copiarlo con un init.
        self.assertEqual(self.manifest.count(f"image: {RUNNER_IMAGE}"), 7)
        self.assertEqual(self.manifest.count(f"image: {CI_RUNNER_IMAGE}"), 7)
        self.assertEqual(self.manifest.count(f"image: {DIND_IMAGE}"), 4)
        self.assertEqual(self.manifest.count("imagePullPolicy: IfNotPresent"), 18)
        self.assertNotIn("image: docker:dind", self.manifest)
        self.assertNotIn("image: ghcr.io/actions/actions-runner:2.335.1\n", self.manifest)

    def test_shared_dind_is_a_resource_bounded_restartable_init_container(self) -> None:
        self.assertNotIn("containerMode:", self.shared_values)
        self.assertIn("initContainers:", self.shared_values)
        self.assertIn('command: ["cp"]', self.shared_values)
        self.assertIn(
            'args: ["-r", "/home/runner/externals/.", "/home/runner/tmpDir/"]',
            self.shared_values,
        )
        self.assertNotIn(
            'command: ["cp", "-r", "/home/runner/externals/.", "/home/runner/tmpDir/"]',
            self.shared_values,
        )
        self.assertIn("name: dind", self.shared_values)
        # 2026-09-16: uploads de registry en paralelo (fuera el cap secuencial).
        self.assertNotIn("--max-concurrent-uploads", self.shared_values)
        self.assertIn("restartPolicy: Always", self.shared_values)
        self.assertIn('cpu: "50m"', self.shared_values)
        self.assertIn('memory: "512Mi"', self.shared_values)

    def test_shared_runner_cpu_reservations_remain_bounded(self) -> None:
        # SC-6845 (27-11): la ventana es solo el documento arc-k8s (x86). Sin
        # el corte, los slices de "name: dind"/"name: runner" se comían también
        # el bloque de arc-k8s-atlantic, que desde entonces lleva requests de
        # cpu mayores a propósito (runner 1, dind 500m: comparten nodo con
        # supervisor-0/orca-atlantic-0, ver tests/test_arc_k8s_atlantic.py) y falseaba
        # esta comprobación sobre el pool de x86.
        shared_doc = self.shared_values.split("name: arc-k8s-atlantic", 1)[0]
        externals = shared_doc.split("name: init-dind-externals", 1)[1]
        externals = externals.split("name: dind", 1)[0]
        dind = shared_doc.split("name: dind", 1)[1]
        dind = dind.split("name: runner", 1)[0]
        runner = shared_doc.split("name: runner", 1)[1]

        self.assertIn('cpu: "5m"', externals)
        self.assertIn('cpu: "50m"', dind)
        self.assertIn('cpu: "100m"', runner)
        self.assertNotIn('cpu: "500m"', runner)

    def test_runner_pods_prefer_spread_but_tolerate_a_node_outage(self) -> None:
        for values in (self.openclaw_values, self.shared_values):
            pod_anti_affinity = values.split("podAntiAffinity:", 1)[1].split(
                "nodeSelector:", 1
            )[0]
            self.assertIn(
                "preferredDuringSchedulingIgnoredDuringExecution:", pod_anti_affinity
            )
            self.assertIn("weight: 100", pod_anti_affinity)
            self.assertNotIn(
                "requiredDuringSchedulingIgnoredDuringExecution:", pod_anti_affinity
            )
            self.assertIn(
                "app.kubernetes.io/part-of: gha-runner-scale-set", pod_anti_affinity
            )
            self.assertIn(
                "topologyKey: kubernetes.io/hostname", pod_anti_affinity
            )

    def test_dind_bridge_mtu_matches_the_pod_network(self) -> None:
        """El bridge de DinD baja a 1230 para no exceder la MTU del pod.

        2026-09-17: dockerd deja su bridge en 1500 salvo que se le diga otra
        cosa, pero la red de pods va a 1230 (overhead de tailnet/WireGuard).
        El contenedor de build emitia tramas que la ruta del pod no podia
        cursar: la conexion abre y llegan las cabeceras — asi que las
        peticiones pequenas parecian sanas — y cualquier transferencia grande
        se quedaba colgada hasta agotar el timeout del step. Solo se
        manifestaba en los nodos cuyo egress no lo rescata por PMTU
        discovery, por lo que parecia un runner inestable y no un fallo de
        configuracion: 30 min colgado en `apt-get update` sobre ks5 y build
        limpio sobre sauvage, con el mismo commit.
        """
        dind_values = self.shared_values.split("name: dind", 1)[1]
        dind_values = dind_values.split("env:", 1)[0]

        self.assertIn("--mtu=1230", dind_values)

    def test_real_render_gate_is_part_of_ci(self) -> None:
        workflow = (ROOT / ".github/workflows/reusable-ci.yml").read_text()
        verifier = ROOT / "scripts/verify_arc_runner_render.sh"
        self.assertTrue(verifier.is_file())
        self.assertIn("scripts/verify_arc_runner_render.sh", workflow)


class ArcSkillsEvalPlacementTest(unittest.TestCase):
    """SC-3635 (security, 2026-10-29): el pool de evaluacion de skills externas.

    Codigo de terceros en DinD: fijado a atlantic (node-pool=ovh-heavy) y con
    su egress acotado por la NetworkPolicy arc-skills-eval-egress (k8s-infra).
    Que el job haga cola si atlantic cae es el comportamiento querido, no un
    fallo: el codigo no confiable no debe aterrizar en otro nodo.
    """

    def setUp(self) -> None:
        import yaml

        documents = yaml.safe_load_all((ROOT / "infra/arc.yaml").read_text())
        self.application = next(
            d
            for d in documents
            if isinstance(d, dict)
            and d.get("kind") == "Application"
            and d["metadata"]["name"] == "arc-skills-eval"
        )
        self.values = yaml.safe_load(self.application["spec"]["source"]["helm"]["values"])

    def test_repo_scoped_to_the_skills_catalog(self) -> None:
        self.assertEqual(
            self.values["githubConfigUrl"],
            "https://github.com/pocharlies-org/k8s-skills-catalog-pocharlies",
        )
        self.assertEqual(self.values["runnerScaleSetName"], "arc-skills-eval")

    def test_pinned_hard_to_the_ovh_heavy_pool(self) -> None:
        spec = self.values["template"]["spec"]
        self.assertEqual(
            spec["nodeSelector"],
            {"kubernetes.io/arch": "amd64", "node-pool": "ovh-heavy"},
        )
        # Sin required nodeAffinity: el nodeSelector ya es el candado duro
        # (atlantic es el unico nodo con la etiqueta). Y sin tolerar edge.
        self.assertNotIn(
            "requiredDuringSchedulingIgnoredDuringExecution",
            str(spec.get("affinity", {})),
        )
        self.assertNotIn("value: edge", str(spec.get("tolerations", [])))

    def test_two_slots_serial_jobs(self) -> None:
        self.assertEqual(self.values["maxRunners"], 2)
        self.assertEqual(self.values["minRunners"], 0)

    def test_dind_pattern_like_shared_pool(self) -> None:
        # containerMode sigue sin usarse (el chart descartaria los resources
        # del sidecar customizado); dind con --mtu=1230 e imagenes pineadas.
        self.assertNotIn("containerMode", self.values)
        text = self.application["spec"]["source"]["helm"]["values"]
        self.assertIn("--mtu=1230", text)
        self.assertIn(f"image: {CI_RUNNER_IMAGE}", text)
        self.assertIn(f"image: {DIND_IMAGE}", text)
        self.assertIn("privileged: true", text)


if __name__ == "__main__":
    unittest.main()
