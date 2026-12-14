using System;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace TowerSpritePipeline
{
    [DisallowMultipleComponent]
    [DefaultExecutionOrder(110)]
    public sealed class TurretProjectile : MonoBehaviour
    {
        public TurretFlight Flight { get; private set; }
        public double StartedAt { get; private set; }
        public Vector3 WorldOrigin { get; private set; }
        public Vector3 WorldTarget { get; private set; }
        public SpriteRenderer VisibleRenderer { get { return overlay && overlay.enabled ? overlay : worldArt; } }

        private TurretActor source;
        private TurretPatrol depthReference;
        private TurretDefinition definition;
        private Matrix4x4 launchFrame;
        private SpriteRenderer worldArt;
        private SpriteRenderer overlay;
        private float spriteDiagonal;

        internal static TurretProjectile Launch(TurretActor actor, TurretFlight flight, double startedAt, double now)
        {
            GameObject projectile = new GameObject(actor.definition.turretId + " projectile");
            if (projectile.scene != actor.gameObject.scene)
                SceneManager.MoveGameObjectToScene(projectile, actor.gameObject.scene);
            TurretProjectile instance = projectile.AddComponent<TurretProjectile>();
            instance.source = actor;
            instance.depthReference = actor.depthReference;
            instance.definition = actor.definition;
            instance.Flight = flight;
            instance.StartedAt = startedAt;
            instance.launchFrame = actor.transform.localToWorldMatrix;
            instance.WorldOrigin = instance.WorldPoint(flight.Origin);
            instance.WorldTarget = instance.WorldPoint(flight.Target);
            instance.spriteDiagonal = actor.definition.projectileSprite.rect.size.magnitude;
            Transform axes = CopyLaunchAxes(actor.transform, projectile.transform);
            instance.worldArt = NewArt(axes, actor.ammoRenderer);
            instance.worldArt.sortingLayerID = actor.Group.sortingLayerID;
            instance.Draw(now);
            return instance;
        }

        // Reproduce the authored axes even when a rotated prefab has a non-uniformly
        // scaled parent. Flattening that hierarchy into lossyScale would skew the shot.
        private static Transform CopyLaunchAxes(Transform sourceAxes, Transform parent)
        {
            if (sourceAxes.parent) parent = CopyLaunchAxes(sourceAxes.parent, parent);
            if (sourceAxes.localScale == Vector3.one && sourceAxes.localRotation == Quaternion.identity) return parent;
            Transform axes = new GameObject("Launch axes").transform;
            axes.SetParent(parent, false);
            axes.localRotation = sourceAxes.localRotation;
            axes.localScale = sourceAxes.localScale;
            return axes;
        }

        private static SpriteRenderer NewArt(Transform parent, SpriteRenderer template)
        {
            GameObject child = new GameObject("Projectile sprite");
            child.layer = template.gameObject.layer;
            child.transform.SetParent(parent, false);
            SpriteRenderer art = child.AddComponent<SpriteRenderer>();
            art.sprite = template.sprite;
            art.sharedMaterial = template.sharedMaterial;
            art.color = template.color;
            art.sortingLayerID = template.sortingLayerID;
            art.maskInteraction = template.maskInteraction;
            return art;
        }

        private Vector3 WorldPoint(TurretPoint pixel)
        {
            return launchFrame.MultiplyPoint3x4(definition.LocalPoint(pixel));
        }

        private void LateUpdate()
        {
            if (Flight != null) Draw(Time.timeAsDouble);
        }

        private void Draw(double now)
        {
            double age = Math.Max(0.0, (now - StartedAt) * 1000.0);
            if (age >= Flight.LifetimeMs)
            {
                worldArt.enabled = false;
                if (overlay) overlay.enabled = false;
                Destroy(gameObject);
                return;
            }

            TurretPoint pixel = Flight.Position(age);
            double angle = Flight.Angle(age);
            double scale = Flight.Scale(age);
            transform.position = WorldPoint(pixel);
            definition.PlaceAmmo(worldArt.transform, Vector3.zero, angle, scale);
            worldArt.sortingOrder = depthReference ? depthReference.FlightOrderAt(transform.position.y)
                                                   : TurretActor.SortAt(transform.position.y);

            // Inside its source canvas the shot can pass above the mechanism yet
            // behind the parapet. A temporary layer supplies that internal order.
            // The unparented flight and its world renderer survive loss of the tower.
            double padding = spriteDiagonal * Math.Max(1.0, scale);
            bool inCanvas = pixel.X >= -padding && pixel.X < definition.canvasSize.x + padding &&
                            pixel.Y >= -padding && pixel.Y < definition.canvasSize.y + padding;
            bool useOverlay = inCanvas && source && source.gameObject.activeInHierarchy && source.Group &&
                              source.Group.enabled && source.transform.localToWorldMatrix == launchFrame;
            worldArt.enabled = !useOverlay;
            if (useOverlay)
            {
                if (!overlay) overlay = NewArt(source.transform, source.ammoRenderer);
                bool inFront = age > 0.000001 && pixel.Y >= definition.ground.y;
                overlay.sortingOrder = inFront ? source.FrontShotOrder : source.BackShotOrder;
                definition.PlaceAmmo(overlay.transform, definition.LocalPoint(pixel), angle, scale);
            }
            if (overlay) overlay.enabled = useOverlay;
        }

        private void OnDisable()
        {
            if (overlay) overlay.enabled = false;
        }

        private void OnDestroy()
        {
            if (overlay) Destroy(overlay.gameObject);
        }
    }
}
