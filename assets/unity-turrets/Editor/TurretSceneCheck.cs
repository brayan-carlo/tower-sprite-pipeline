using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace TowerSpritePipeline.Editor
{
    public static class TurretSceneCheck
    {
        private const string Menu = "Tools/Tower Sprite Pipeline/Verificar demo de torretas";
        private const string Key = "TowerSpritePipeline.TurretSceneCheck.";
        private static readonly string[] Phases = { "ready", "prepare", "release", "reload" };
        private static Observation observation;
        private static string playError;

        private static bool Active { get { return SessionState.GetBool(Key + "Active", false); } }

        [MenuItem(Menu, true)]
        private static bool CanRun() { return !Active && !EditorApplication.isPlayingOrWillChangePlaymode; }

        [MenuItem(Menu)]
        private static void RunInEditor() { Start(null); }

        // Unity -batchmode -projectPath ... -executeMethod TowerSpritePipeline.Editor.TurretSceneCheck.RunBatch
        // -turretScene Assets/TowerSpritePipeline/<pack>/Scenes/DemoTorretas.unity (omit -quit).
        public static void RunBatch()
        {
            if (!Application.isBatchMode) { Debug.LogError("RunBatch requiere Unity en modo batch."); return; }
            string[] args = Environment.GetCommandLineArgs();
            int sceneArg = Array.FindIndex(args, arg => arg.Equals("-turretScene", StringComparison.OrdinalIgnoreCase));
            if (Array.Exists(args, arg => arg.Equals("-quit", StringComparison.OrdinalIgnoreCase)) ||
                (sceneArg >= 0 && sceneArg + 1 >= args.Length))
            {
                Finish(false, "Ejecutá sin -quit y pasá la ruta de la escena después de -turretScene.");
                return;
            }
            Start(sceneArg < 0 ? null : args[sceneArg + 1]);
        }

        private static bool IsDemoPath(string path)
        {
            string[] parts = (path ?? "").Split('/');
            return parts.Length == 5 && parts[0] == "Assets" && parts[1] == "TowerSpritePipeline" &&
                parts[2].Length > 0 && parts[2] != "." && parts[2] != ".." && !parts[2].Contains("\\") &&
                parts[3] == "Scenes" && parts[4] == "DemoTorretas.unity";
        }

        private static void Start(string batchScene)
        {
            try
            {
                Require(CanRun(), "Hay una reproducción o una comprobación en curso.");
                Scene scene = SceneManager.GetActiveScene();
                string path = batchScene ?? scene.path;
                Require(IsDemoPath(path), "Abrí DemoTorretas desde la carpeta Scenes del paquete.");
                for (int i = 0; i < SceneManager.sceneCount; i++)
                    Require(!SceneManager.GetSceneAt(i).isDirty, "Hay cambios de escena pendientes. Conservá esos cambios antes de iniciar la prueba.");
                if (batchScene != null && scene.path != path)
                {
                    Require(AssetDatabase.LoadAssetAtPath<SceneAsset>(path) != null, "Escena ausente: " + path);
                    scene = EditorSceneManager.OpenScene(path, OpenSceneMode.Single);
                }
                Require(SceneManager.sceneCount == 1, "Abrí la demo como escena única para probar sus objetos.");
                var startScene = EditorSceneManager.playModeStartScene;
                Require(startScene == null || AssetDatabase.GetAssetPath(startScene) == path,
                    "El proyecto tiene otra escena inicial de Play Mode.");
                CheckAssets(scene);
                observation = null;
                playError = null;
                SessionState.SetString(Key + "Scene", path);
                SessionState.SetFloat(Key + "Start", (float)EditorApplication.timeSinceStartup);
                SessionState.SetBool(Key + "Playing", false);
                SessionState.SetBool(Key + "Active", true);
                Attach();
                EditorApplication.EnterPlaymode();
            }
            catch (Exception error) { Finish(false, error.Message); }
        }

        // On import this callback only reconnects a check that explicitly requested Play Mode.
        [InitializeOnLoadMethod]
        private static void ResumeAfterReload() { if (Active) Attach(); }

        private static void Attach()
        {
            Detach();
            EditorApplication.playModeStateChanged += PlayStateChanged;
            EditorApplication.update += Poll;
            Application.logMessageReceived += OnLog;
        }

        private static void Detach()
        {
            EditorApplication.playModeStateChanged -= PlayStateChanged;
            EditorApplication.update -= Poll;
            Application.logMessageReceived -= OnLog;
        }

        private static void PlayStateChanged(PlayModeStateChange state)
        {
            if (state == PlayModeStateChange.EnteredPlayMode) SessionState.SetBool(Key + "Playing", true);
            if (state == PlayModeStateChange.ExitingPlayMode && Active)
                Finish(false, "Play Mode terminó antes de completar el recorrido.", false);
        }

        private static void OnLog(string message, string stack, LogType kind)
        {
            if (playError == null && (kind == LogType.Error || kind == LogType.Exception || kind == LogType.Assert))
                playError = message;
        }

        private static void Poll()
        {
            try
            {
                if (playError != null) throw new Exception(playError);
                double wall = EditorApplication.timeSinceStartup - SessionState.GetFloat(Key + "Start", 0f);
                if (!SessionState.GetBool(Key + "Playing", false) || !Application.isPlaying)
                {
                    Require(wall < 180, "El Editor no entró en Play Mode a tiempo.");
                    return;
                }
                if (observation == null)
                {
                    Scene scene = SceneManager.GetActiveScene();
                    Require(scene.path == SessionState.GetString(Key + "Scene", ""), "Play Mode abrió otra escena.");
                    observation = new Observation(scene);
                }
                if (observation.Sample()) { Finish(true, observation.Report()); return; }
                if (Time.timeAsDouble - observation.Started >= observation.Budget || wall >= Math.Max(180.0, observation.Budget * 4))
                    throw new InvalidOperationException("Se agotó el tiempo. " + observation.Report());
            }
            catch (Exception error) { Finish(false, error.Message); }
        }

        private static void Finish(bool success, string detail, bool stopPlay = true)
        {
            bool owned = Active;
            SessionState.SetBool(Key + "Active", false);
            SessionState.SetBool(Key + "Playing", false);
            Detach();
            if (success) Debug.Log("UAT torretas OK. " + detail);
            else Debug.LogError("UAT torretas fallida. " + detail);
            if (Application.isBatchMode) EditorApplication.Exit(success ? 0 : 1);
            else if (owned && stopPlay && EditorApplication.isPlayingOrWillChangePlaymode) EditorApplication.ExitPlaymode();
        }

        private static void Require(bool ok, string message)
        {
            if (!ok) throw new InvalidOperationException(message);
        }

        private static T[] InScene<T>(Scene scene) where T : Component
        {
            return scene.GetRootGameObjects().SelectMany(root => root.GetComponentsInChildren<T>(true)).ToArray();
        }

        private static TurretPose[] Poses(TurretView view, string phase)
        {
            int index = Array.IndexOf(Phases, phase);
            Require(view != null && index >= 0, "Falta una vista o fase: " + phase);
            return view.Poses(index);
        }

        private static void CheckAssets(Scene scene)
        {
            var patrols = InScene<TurretPatrol>(scene);
            var cameras = InScene<TurretMapCamera>(scene);
            var actors = InScene<TurretActor>(scene);
            Require(patrols.Length == 1 && cameras.Length == 1 && actors.Length > 0, "Faltan la patrulla, la cámara o las torretas.");
            var patrol = patrols[0];
            Require(patrol.isActiveAndEnabled && patrol.body && AssetDatabase.Contains(patrol.body.sprite) &&
                patrol.waypoints != null && patrol.waypoints.Length >= 2 && patrol.speed > 0, "Revisá el enemigo, su sprite y sus puntos de ruta.");
            var camera = cameras[0].GetComponent<Camera>();
            Require(cameras[0].isActiveAndEnabled && camera && camera.enabled && camera.orthographic,
                "La cámara ortográfica de la demo debe estar activa.");
            Require(InScene<SpriteRenderer>(scene).Any(r => r.enabled && r.sprite && AssetDatabase.Contains(r.sprite) &&
                !r.GetComponentInParent<TurretActor>() && !r.GetComponentInParent<TurretPatrol>()), "Falta el sprite del mapa.");

            var sources = new HashSet<GameObject>();
            var sprites = new HashSet<Sprite>();
            foreach (var actor in actors)
            {
                GameObject source = PrefabUtility.GetCorrespondingObjectFromSource(actor.gameObject);
                var d = actor.definition;
                Require(actor.isActiveAndEnabled && source && PrefabUtility.GetPrefabInstanceStatus(actor.gameObject) == PrefabInstanceStatus.Connected,
                    actor.name + ": la instancia perdió el vínculo con el prefab.");
                sources.Add(source);
                Require(actor.target == patrol.transform && d && AssetDatabase.Contains(d) &&
                    source.GetComponent<TurretActor>().definition == d, actor.name + ": revisá la definición y el objetivo.");
                Require(actor.baseRenderer && actor.bodyRenderer && actor.ammoRenderer && (!d.frontSprite || actor.frontRenderer) &&
                    actor.baseRenderer.sprite == d.baseSprite && actor.ammoRenderer.sprite == d.projectileSprite &&
                    (!actor.frontRenderer || actor.frontRenderer.sprite == d.frontSprite) && d.baseSprite && d.projectileSprite && d.pixelsPerUnit > 0,
                    actor.name + ": faltan sprites o renderizadores.");
                sprites.Add(d.baseSprite);
                sprites.Add(d.projectileSprite);
                if (d.frontSprite) sprites.Add(d.frontSprite);
                Require(d.views != null && d.views.Length == 8 && d.timingMs != null && d.timingMs.Length == 4 &&
                    d.timingMs.All(time => time > 0), actor.name + ": revisá las ocho vistas y las cuatro duraciones.");
                foreach (var view in d.views)
                    foreach (var phase in Phases)
                    {
                        var poses = Poses(view, phase);
                        Require(poses != null && poses.Length > 0, actor.name + ": vista sin poses de " + phase);
                        foreach (var pose in poses)
                        {
                            Require(pose != null, actor.name + ": pose ausente en " + phase);
                            sprites.Add(pose.sprite);
                        }
                    }
                int tracks = d.ambient == null ? 0 : d.ambient.Length;
                Require((actor.ambientRenderers == null ? 0 : actor.ambientRenderers.Length) == tracks,
                    actor.name + ": cantidad incorrecta de renderizadores de ambiente.");
                for (int i = 0; i < tracks; i++)
                {
                    var track = d.ambient[i];
                    Require(actor.ambientRenderers[i] && track != null && track.frames != null &&
                        track.frames.Length > 0 && track.frameMs > 0 && track.HasValidDirection,
                        actor.name + ": revisá la pista " + i);
                    foreach (var sprite in track.frames) sprites.Add(sprite);
                }
            }
            Require(sprites.All(sprite => sprite && AssetDatabase.Contains(sprite)), "Una pose, pista o capa perdió su sprite importado.");
            string pack = scene.path.Substring(0, scene.path.LastIndexOf("/Scenes/", StringComparison.Ordinal));
            var prefabs = AssetDatabase.FindAssets("t:Prefab", new[] { pack })
                .Select(guid => AssetDatabase.LoadAssetAtPath<GameObject>(AssetDatabase.GUIDToAssetPath(guid)))
                .Where(prefab => prefab && prefab.GetComponent<TurretActor>());
            Require(sources.SetEquals(prefabs), "La demo debe contener una instancia vinculada de cada prefab de torreta del paquete.");
        }

        private sealed class Observation
        {
            public readonly double Started, Budget;
            private readonly double lap;
            private readonly TurretPatrol patrol;
            private readonly TowerSample[] towers;
            private readonly bool[] visited;
            private Vector2 last;
            private double previousTime;

            public Observation(Scene scene)
            {
                patrol = InScene<TurretPatrol>(scene).Single();
                towers = InScene<TurretActor>(scene).Select(a => new TowerSample(a)).ToArray();
                visited = new bool[patrol.waypoints.Length];
                for (int i = 0; i < visited.Length; i++)
                    lap += Vector2.Distance(patrol.waypoints[i], patrol.waypoints[(i + 1) % visited.Length]) / patrol.speed;
                Require(lap > 0, "El recorrido del enemigo tiene longitud cero.");
                last = patrol.transform.position;
                Started = previousTime = Time.timeAsDouble;
                Budget = lap * 2 + towers.Max(t => t.Actor.definition.timingMs.Sum(v => (double)v)) * .003 + 10;
            }

            public bool Sample()
            {
                double now = Time.timeAsDouble;
                if (now <= previousTime) return false;
                float dt = (float)(now - previousTime);
                Vector2 position = patrol.transform.position;
                Vector2 travel = position - last;
                float tolerance = Mathf.Max(.015f, patrol.speed * Mathf.Min(dt, .15f));
                for (int i = 0; i < visited.Length; i++)
                {
                    Vector2 point = patrol.waypoints[i];
                    float fraction = travel.sqrMagnitude == 0 ? 0 : Mathf.Clamp01(Vector2.Dot(point - last, travel) / travel.sqrMagnitude);
                    if (Vector2.Distance(last + fraction * travel, point) <= tolerance) visited[i] = true;
                }
                foreach (var tower in towers) tower.Sample(patrol.transform, dt);
                last = position;
                previousTime = now;
                return now - Started >= lap && visited.All(hit => hit) && towers.All(t => t.Complete);
            }

            public string Report()
            {
                return "Ruta " + visited.Count(hit => hit) + "/" + visited.Length + ". " +
                    string.Join(" | ", towers.Select(t => t.Report()).ToArray());
            }
        }

        private sealed class TowerSample
        {
            public readonly TurretActor Actor;
            private readonly HashSet<int> expected = new HashSet<int>(), matched = new HashSet<int>();
            private readonly HashSet<string> phases = new HashSet<string>();
            private readonly Sprite[] previousAmbient;
            private readonly bool[] movingAmbient;
            private readonly bool[] visitedAmbient;
            private int sector = -1;
            private float dwell;
            private bool flew, arc;

            public TowerSample(TurretActor actor)
            {
                Actor = actor;
                int count = actor.definition.ambient == null ? 0 : actor.definition.ambient.Length;
                previousAmbient = new Sprite[count];
                movingAmbient = new bool[count];
                visitedAmbient = new bool[count];
                for (int i = 0; i < count; i++)
                    movingAmbient[i] = actor.definition.ambient[i].frames.Distinct().Count() == 1;
            }

            public bool Complete
            {
                get { return expected.Count > 0 && expected.IsSubsetOf(matched) && phases.Count == 4 &&
                    Actor.ShotsFired >= 2 && flew && (!NeedsArc || arc) &&
                    Enumerable.Range(0, movingAmbient.Length).All(i => !visitedAmbient[i] || movingAmbient[i]); }
            }

            private bool NeedsArc { get { return !Actor.definition.projectileRotates && Actor.definition.projectileArc > 0; } }

            public void Sample(Transform target, float dt)
            {
                var d = Actor.definition;
                int view = Actor.DirectionIndex;
                string phase = Actor.CurrentPhase;
                Require(Actor.target == target && view >= 0 && view < 8, Actor.name + ": perdió el objetivo o la vista.");
                var poses = Poses(d.views[view], phase);
                Require(Actor.bodyRenderer.enabled && poses.Any(p => p.sprite == Actor.bodyRenderer.sprite && p.loaded == Actor.ammoRenderer.enabled),
                    Actor.name + ": la pose visible y la munición deben coincidir con la vista y fase actuales.");
                phases.Add(phase);
                Vector2 delta = target.position - Actor.transform.position;
                float bearing = Mathf.Atan2(-delta.y, delta.x) * Mathf.Rad2Deg;
                int desired = (Mathf.RoundToInt(bearing / 45f) + 8) % 8;
                bool centered = delta.sqrMagnitude > .000001f && Mathf.Abs(Mathf.DeltaAngle(bearing, desired * 45f)) < 18f;
                if (!centered || desired != sector) dwell = 0;
                sector = desired;
                if (centered)
                {
                    dwell += Mathf.Min(dt, .15f);
                    if (dwell >= .15f) expected.Add(desired);
                    if (view == desired) matched.Add(desired);
                }
                for (int i = 0; i < previousAmbient.Length; i++)
                {
                    var renderer = Actor.ambientRenderers[i];
                    var track = d.ambient[i];
                    bool active = track.MatchesDirection(view);
                    Require(renderer.enabled == active, Actor.name + ": pista ambiental en una vista incorrecta.");
                    if (!active)
                    {
                        previousAmbient[i] = null;
                        continue;
                    }
                    visitedAmbient[i] = true;
                    var sprite = renderer.sprite;
                    Require(sprite, Actor.name + ": pista ambiental invisible.");
                    if (previousAmbient[i] && sprite != previousAmbient[i] && phase != "ready") movingAmbient[i] = true;
                    previousAmbient[i] = sprite;
                }
                var shot = Actor.CurrentProjectile;
                if (!shot || shot.Flight == null) return;
                Require(!shot.transform.IsChildOf(Actor.transform), Actor.name + ": el proyectil sigue acoplado.");
                double u = (Time.timeAsDouble - shot.StartedAt) * 1000 / shot.Flight.TravelMs;
                if (u <= .12 || u >= .88) return;
                Vector3 position = shot.transform.position;
                var art = shot.VisibleRenderer;
                if ((position - shot.WorldOrigin).sqrMagnitude > .000001f && art && art.enabled && art.sprite == d.projectileSprite) flew = true;
                float baseline = Mathf.Lerp(shot.WorldOrigin.y, shot.WorldTarget.y, (float)u);
                if (position.y > baseline + .0001f) arc = true;
            }

            public string Report()
            {
                return Actor.name + ": vistas coincidentes " + matched.Count + " (ruta " + expected.Count + "), fases " +
                    string.Join(",", Phases.Where(phases.Contains).ToArray()) + ", disparos " + Actor.ShotsFired +
                    ", vuelo " + flew + (NeedsArc ? ", arco " + arc : "") + ", ambiente " +
                    Enumerable.Range(0, movingAmbient.Length).Count(i => visitedAmbient[i] && movingAmbient[i]) +
                    "/" + visitedAmbient.Count(value => value) + " pistas visitadas (total " + movingAmbient.Length + ")";
            }
        }
    }
}
