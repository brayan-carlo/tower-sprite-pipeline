using System;
using UnityEngine;
using UnityEngine.Rendering;

namespace TowerSpritePipeline
{
    // Optional for a target with a known path. The timestamp uses Time.timeAsDouble.
    // A regular Transform works with no component or registration.
    public interface ITurretTargetPath
    {
        Vector3 PositionAt(double unityTimeSeconds);
    }

    [DisallowMultipleComponent]
    [DefaultExecutionOrder(100)]
    public sealed class TurretActor : MonoBehaviour
    {
        public TurretDefinition definition;
        public Transform target;
        public TurretPatrol depthReference;
        public SpriteRenderer baseRenderer;
        public SpriteRenderer bodyRenderer;
        public SpriteRenderer ammoRenderer;
        public SpriteRenderer frontRenderer;
        public SpriteRenderer[] ambientRenderers;

        public int DirectionIndex { get { return clock != null ? clock.DirectionIndex : (definition ? definition.initialDirection : 0); } }
        public string CurrentPhase { get { return clock != null ? clock.CurrentPhase : "ready"; } }
        public int ShotsFired { get { return clock != null ? clock.ShotsFired : 0; } }
        public TurretProjectile CurrentProjectile { get; private set; }
        internal SortingGroup Group { get; private set; }
        internal int BackShotOrder { get { return definition.ambient.Length + 3; } }
        internal int FrontShotOrder { get { return 2 * definition.ambient.Length + 5; } }

        private struct TargetFrame
        {
            public int id;
            public Vector3 position;
            public ITurretTargetPath path;
        }

        private TurretCombatClock clock;
        private Func<long, TurretPoint?> sampleTarget;
        private Action<long, int, TurretPoint> emitShot;
        private Transform cachedTarget;
        private MonoBehaviour cachedPath;
        private TargetFrame previous;
        private TargetFrame current;
        private long previousMs;
        private long currentMs;
        private double epoch;
        private double frameTime;
        private bool resume;

        public static int SortAt(float worldY)
        {
            return Mathf.RoundToInt(Mathf.Clamp(-worldY * 100f, -32000f, 32000f));
        }

        public void SetTarget(Transform nextTarget)
        {
            target = nextTarget;
        }

        private void Awake()
        {
            Group = GetComponent<SortingGroup>();
            if (!Group)
            {
                Group = gameObject.AddComponent<SortingGroup>();
                if (baseRenderer) Group.sortingLayerID = baseRenderer.sortingLayerID;
            }
            Group.sortAtRoot = true;
        }

        private void OnEnable()
        {
            resume = true;
        }

        private void Start()
        {
            if (!definition || !definition.HasPlayableArt() || !baseRenderer || !bodyRenderer || !ammoRenderer ||
                (definition.frontSprite && !frontRenderer) || ambientRenderers == null ||
                ambientRenderers.Length != definition.ambient.Length || Array.Exists(ambientRenderers, layer => !layer))
            {
                Debug.LogError("The turret prefab needs a complete definition and one renderer per authored layer.", this);
                enabled = false;
                return;
            }
            clock = new TurretCombatClock(definition.initialDirection, definition.timingMs,
                                         new TurretPoint(definition.ground.x, definition.ground.y));
            sampleTarget = TargetAt;
            emitShot = Fire;
            SetUpLayers();
        }

        private void SetUpLayers()
        {
            int n = definition.ambient.Length;
            Vector3 center = definition.LocalPoint(new TurretPoint(definition.canvasSize.x / 2.0, definition.canvasSize.y / 2.0));
            PlaceLayer(baseRenderer, definition.baseSprite, center, 0);
            PlaceLayer(bodyRenderer, definition.PoseAt(DirectionIndex, 0, 0).sprite, center, n + 1);
            ammoRenderer.sprite = definition.projectileSprite;
            ammoRenderer.sortingOrder = n + 2;
            if (frontRenderer) PlaceLayer(frontRenderer, definition.frontSprite, center, n + 4);
            for (int i = 0; i < n; i++)
            {
                TurretAmbient track = definition.ambient[i];
                PlaceLayer(ambientRenderers[i], track.frames[0], center, track.front ? n + 5 + i : 1 + i);
                ambientRenderers[i].enabled = track.MatchesDirection(DirectionIndex);
            }
        }

        private static void PlaceLayer(SpriteRenderer layer, Sprite sprite, Vector3 center, int order)
        {
            layer.sprite = sprite;
            layer.sortingOrder = order;
            layer.transform.localPosition = center;
            layer.transform.localRotation = Quaternion.identity;
            layer.transform.localScale = Vector3.one;
        }

        private TargetFrame CaptureTarget()
        {
            if (!target || !target.gameObject.activeInHierarchy) return new TargetFrame();
            if (cachedTarget != target)
            {
                cachedTarget = target;
                cachedPath = target.GetComponent(typeof(ITurretTargetPath)) as MonoBehaviour;
            }
            return new TargetFrame {
                id = target.GetInstanceID(),
                position = target.position,
                path = cachedPath && cachedPath.isActiveAndEnabled ? (ITurretTargetPath)cachedPath : null
            };
        }

        private TurretPoint? TargetAt(long timeMs)
        {
            bool sameTarget = previous.id == current.id;
            // A change of target or visibility takes effect at its observed timestamp.
            TargetFrame sample = !sameTarget && timeMs < currentMs ? previous : current;
            if (sample.id == 0) return null;
            Vector3 world = sample.position;
            if ((sample.path as UnityEngine.Object) != null)
                world = sample.path.PositionAt(epoch + timeMs / 1000.0);
            else if (sameTarget && currentMs > previousMs)
                world = Vector3.Lerp(previous.position, current.position, (float)(timeMs - previousMs) / (currentMs - previousMs));
            return definition.PackagePoint(transform.InverseTransformVector(world - transform.position));
        }

        private void LateUpdate()
        {
            if (clock == null) return;
            frameTime = Time.timeAsDouble;
            current = CaptureTarget();
            previousMs = clock.TimeMs;
            if (resume)
            {
                // Disabled towers pause combat. Existing projectiles and the shared
                // scene clock for cloth and fire continue on their own.
                epoch = frameTime - previousMs / 1000.0;
                previous = current;
                resume = false;
            }
            currentMs = Math.Max(previousMs, (long)Math.Floor((frameTime - epoch) * 1000.0 + 0.000001));
            clock.Advance(currentMs, sampleTarget, emitShot);
            previous = current;
            Group.sortingOrder = depthReference ? depthReference.OrderAt(transform.position.y, false)
                                                : SortAt(transform.position.y);
            Draw((long)(Time.timeSinceLevelLoadAsDouble * 1000.0));
        }

        private void Draw(long sceneMs)
        {
            TurretPose pose = definition.PoseAt(clock.DirectionIndex, clock.PhaseIndex, clock.ElapsedMs);
            bodyRenderer.sprite = pose.sprite;
            ammoRenderer.enabled = pose.loaded;
            if (pose.loaded)
            {
                Vector3 socket = definition.LocalPoint(new TurretPoint(pose.socket.x, pose.socket.y));
                definition.PlaceAmmo(ammoRenderer.transform, socket, pose.hasAngle ? pose.ammoAngle : clock.DirectionIndex * 45, pose.ammoScale);
            }
            for (int i = 0; i < ambientRenderers.Length; i++)
            {
                TurretAmbient track = definition.ambient[i];
                ambientRenderers[i].enabled = track.MatchesDirection(clock.DirectionIndex);
                ambientRenderers[i].sprite = track.frames[(int)(sceneMs / track.frameMs % track.frames.Length)];
            }
        }

        private void Fire(long timeMs, int direction, TurretPoint targetPixel)
        {
            TurretPose release = definition.views[direction].release[0];
            TurretPoint origin = new TurretPoint(release.socket.x, release.socket.y);
            int extent = Math.Max(definition.canvasSize.x, definition.canvasSize.y);
            TurretFlight flight = new TurretFlight(origin, targetPixel, direction, extent,
                definition.projectileRotates, release.hasAngle, release.ammoAngle, release.ammoScale, definition.projectileArc);
            double startedAt = epoch + timeMs / 1000.0;
            if ((frameTime - startedAt) * 1000.0 < flight.LifetimeMs)
                CurrentProjectile = TurretProjectile.Launch(this, flight, startedAt, frameTime);
        }
    }
}
