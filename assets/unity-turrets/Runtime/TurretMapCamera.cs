using UnityEngine;

namespace TowerSpritePipeline
{
    [RequireComponent(typeof(Camera))]
    public sealed class TurretMapCamera : MonoBehaviour
    {
        public Vector2 mapSize = new Vector2(9.6f, 5.4f);
        private Camera mapCamera;

        private void OnEnable()
        {
            mapCamera = GetComponent<Camera>();
            mapCamera.orthographic = true;
            Fit();
        }

        private void LateUpdate()
        {
            Fit();
        }

        private void Fit()
        {
            if (mapCamera.aspect > 0f && mapSize.x > 0f && mapSize.y > 0f)
                mapCamera.orthographicSize = Mathf.Max(mapSize.y, mapSize.x / mapCamera.aspect) * 0.5f;
        }
    }
}
