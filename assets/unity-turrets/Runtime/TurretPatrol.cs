using System;
using UnityEngine;

namespace TowerSpritePipeline
{
    [DefaultExecutionOrder(-200)]
    public sealed class TurretPatrol : MonoBehaviour, ITurretTargetPath
    {
        public Vector2[] waypoints;
        // From the map's distinct support pixels, in descending Unity Y.
        public float[] towerWorldY;
        [Min(0.001f)] public float speed = 1f;
        public SpriteRenderer body;

        private double epoch;
        private double[] distances;
        private Vector3 startPosition;
        private float bodyUnflippedX;

        internal int OrderAt(float worldY, bool actor)
        {
            // A patrol from an older scene has no map levels.
            if (towerWorldY == null || towerWorldY.Length == 0)
                return TurretActor.SortAt(worldY) + (actor ? 1 : 0);
            int lo = 0, hi = towerWorldY.Length;
            while (lo < hi)
            {
                int mid = lo + (hi - lo) / 2;
                float support = towerWorldY[mid];
                if (support > worldY || (actor && support == worldY)) lo = mid + 1;
                else hi = mid;
            }
            // Same ranks as _map_depth in the scene exporter. Only equal feet
            // move the actor into the interval in front of that support.
            return 4 * lo - 2 * towerWorldY.Length + (actor ? 0 : 2);
        }

        internal int FlightOrderAt(float worldY)
        {
            if (towerWorldY == null || towerWorldY.Length == 0)
                return TurretActor.SortAt(worldY);
            return OrderAt(worldY, true) + (worldY < transform.position.y ? 1 : -1);
        }

        private void Start()
        {
            startPosition = transform.position;
            if (body != null) bodyUnflippedX = body.transform.localPosition.x;
            epoch = Time.timeAsDouble;
            int count = waypoints == null ? 0 : waypoints.Length;
            distances = new double[count + 1];
            for (int i = 0; i < count; i++)
            {
                distances[i + 1] = distances[i] + Vector2.Distance(waypoints[i], waypoints[(i + 1) % count]);
            }
            Place(epoch);
        }

        public Vector3 PositionAt(double unityTimeSeconds)
        {
            if (distances == null || distances.Length < 3 || distances[distances.Length - 1] <= 0.0)
                return startPosition;
            double total = distances[distances.Length - 1];
            double length = Math.Max(0.0, unityTimeSeconds - epoch) * Math.Max(0f, speed) % total;
            int index = Array.BinarySearch(distances, length);
            if (index < 0) index = ~index - 1;
            index = Math.Min(index, waypoints.Length - 1);
            double segment = distances[index + 1] - distances[index];
            float t = segment > 0.0 ? (float)((length - distances[index]) / segment) : 0f;
            Vector2 point = Vector2.Lerp(waypoints[index], waypoints[(index + 1) % waypoints.Length], t);
            return new Vector3(point.x, point.y, startPosition.z);
        }

        private void Update()
        {
            Place(Time.timeAsDouble);
        }

        private void Place(double sceneTime)
        {
            Vector3 point = PositionAt(sceneTime);
            float dx = point.x - transform.position.x;
            transform.position = point;
            if (body != null)
            {
                body.sortingOrder = OrderAt(point.y, true);
                if (Mathf.Abs(dx) > 0.0001f) body.flipX = dx < 0f;
                Transform bodyTransform = body.transform;
                Vector3 offset = bodyTransform.localPosition;
                // Mirror the offset around the feet, along with the sprite.
                offset.x = body.flipX ? -bodyUnflippedX : bodyUnflippedX;
                bodyTransform.localPosition = offset;
            }
        }
    }
}
