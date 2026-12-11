using System;
using UnityEngine;

namespace TowerSpritePipeline
{
    [Serializable]
    public sealed class TurretPose
    {
        public Sprite sprite;
        public Vector2 socket;
        public bool loaded;
        public bool hasAngle;
        public float ammoAngle;
        public float ammoScale = 1f;
    }

    [Serializable]
    public sealed class TurretView
    {
        public TurretPose[] ready;
        public TurretPose[] prepare;
        public TurretPose[] release;
        public TurretPose[] reload;

        public TurretPose[] Poses(int phase)
        {
            switch (phase)
            {
                case 0: return ready;
                case 1: return prepare;
                case 2: return release;
                case 3: return reload;
                default: throw new ArgumentOutOfRangeException("phase");
            }
        }
    }

    [Serializable]
    public sealed class TurretAmbient
    {
        public string id;
        public bool front;
        public bool directional;
        public int direction;
        public int frameMs;
        public Sprite[] frames;

        public bool HasValidDirection { get { return !directional || (direction >= 0 && direction < 8); } }

        public bool MatchesDirection(int view)
        {
            return !directional || direction == view;
        }
    }

    [CreateAssetMenu(menuName = "Tower Sprite Pipeline/Turret Definition")]
    public sealed class TurretDefinition : ScriptableObject
    {
        public string turretId;
        public Vector2Int canvasSize;
        public Vector2 ground;
        public float pixelsPerUnit = 100f;
        public Sprite baseSprite;
        public Sprite frontSprite;
        public int initialDirection;
        public int[] timingMs;
        public TurretView[] views;
        public TurretAmbient[] ambient;
        public Sprite projectileSprite;
        public Vector2 projectilePivot;
        public bool projectileRotates;
        public float projectileArc;

        public TurretPose PoseAt(int direction, int phase, long elapsedMs)
        {
            TurretPose[] poses = views[direction].Poses(phase);
            int duration = timingMs[phase];
            long t = phase == 0 ? elapsedMs % duration : Math.Min(elapsedMs, duration - 1);
            return poses[(int)(t * poses.Length / duration)];
        }

        internal bool HasPlayableArt()
        {
            if (!baseSprite || !projectileSprite || pixelsPerUnit <= 0 || canvasSize.x <= 0 || canvasSize.y <= 0 ||
                views == null || views.Length != 8 || initialDirection < 0 || initialDirection >= 8 ||
                timingMs == null || timingMs.Length != 4 || ambient == null) return false;
            for (int phase = 0; phase < 4; phase++)
            {
                if (timingMs[phase] <= 0) return false;
                foreach (TurretView view in views)
                {
                    if (view == null) return false;
                    TurretPose[] poses = view.Poses(phase);
                    if (poses == null || poses.Length == 0) return false;
                    foreach (TurretPose pose in poses)
                        if (pose == null || !pose.sprite || pose.ammoScale <= 0 || (phase == 2 && pose.loaded)) return false;
                }
            }
            foreach (TurretAmbient track in ambient)
                if (track == null || !track.HasValidDirection ||
                    track.frameMs <= 0 || track.frames == null || track.frames.Length == 0 ||
                    Array.Exists(track.frames, frame => !frame)) return false;
            return true;
        }

        internal TurretPoint PackagePoint(Vector3 local)
        {
            return new TurretPoint(ground.x + local.x * pixelsPerUnit, ground.y - local.y * pixelsPerUnit);
        }

        internal Vector3 LocalPoint(TurretPoint pixel)
        {
            return new Vector3((float)((pixel.X - ground.x) / pixelsPerUnit),
                               (float)((ground.y - pixel.Y) / pixelsPerUnit), 0f);
        }

        // All imports have a centered pivot. Scale only the artwork's X axis, then
        // rotate the center offset around the authored attachment point.
        internal void PlaceAmmo(Transform artwork, Vector3 socket, double clockwiseAngle, double horizontalScale)
        {
            Vector2 center = projectileSprite.pivot;
            Vector3 offset = new Vector3(center.x - projectilePivot.x,
                                         projectilePivot.y + center.y - projectileSprite.rect.height, 0f) / pixelsPerUnit;
            Vector3 scale = new Vector3((float)horizontalScale, 1f, 1f);
            Quaternion rotation = projectileRotates ? Quaternion.Euler(0f, 0f, -(float)clockwiseAngle) : Quaternion.identity;
            artwork.localRotation = rotation;
            artwork.localScale = scale;
            artwork.localPosition = socket + rotation * Vector3.Scale(offset, scale);
        }
    }
}
