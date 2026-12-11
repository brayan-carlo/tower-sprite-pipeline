using System;

namespace TowerSpritePipeline
{
    // Positions in the authored image, with positive Y pointing down.
    public struct TurretPoint
    {
        public readonly double X;
        public readonly double Y;

        public TurretPoint(double x, double y)
        {
            X = x;
            Y = y;
        }
    }

    public sealed class TurretCombatClock
    {
        private const int SampleMs = 10;
        private const int TurnMs = 70;
        private const double TrackingLimit = 22.5 + 4.0;
        private static readonly string[] PhaseNames = { "ready", "prepare", "release", "reload" };
        private readonly TurretPoint ground;
        private readonly int[] durations;
        private long phaseStart;
        private long nextSample;
        private long nextTurn;
        private bool hasTarget;

        public int DirectionIndex { get; private set; }
        public int PhaseIndex { get; private set; }
        public string CurrentPhase { get { return PhaseNames[PhaseIndex]; } }
        public long TimeMs { get; private set; }
        public long ElapsedMs { get { return TimeMs - phaseStart; } }
        public int ShotsFired { get; private set; }

        public TurretCombatClock(int initialDirection, int[] timingMs, TurretPoint ground)
        {
            if (initialDirection < 0 || initialDirection >= 8)
                throw new ArgumentOutOfRangeException("initialDirection");
            if (timingMs == null || timingMs.Length != 4 || Array.Exists(timingMs, t => t <= 0))
                throw new ArgumentException("Four positive phase durations are required.", "timingMs");

            DirectionIndex = initialDirection;
            durations = (int[])timingMs.Clone();
            this.ground = ground;
        }

        // The sampler may supply a continuous path. A dropped display frame still
        // visits every simulation tick and every exact (including off-tick) phase end.
        public void Advance(long untilMs, Func<long, TurretPoint?> targetAt,
                            Action<long, int, TurretPoint> emit = null)
        {
            if (untilMs < TimeMs) throw new ArgumentOutOfRangeException("untilMs");
            if (targetAt == null) throw new ArgumentNullException("targetAt");

            while (nextSample <= untilMs)
            {
                TimeMs = nextSample;
                Step(targetAt(TimeMs), emit);
                long tick = (TimeMs / SampleMs + 1) * SampleMs;
                long deadline = phaseStart + durations[PhaseIndex];
                nextSample = deadline > TimeMs ? Math.Min(tick, deadline) : tick;
            }
            TimeMs = untilMs;
        }

        private void ChangePhase(int phase)
        {
            PhaseIndex = phase;
            phaseStart = TimeMs;
        }

        private static double SectorDelta(double bearing, int direction)
        {
            double delta = bearing - direction * 45.0;
            return delta - 360.0 * Math.Floor((delta + 180.0) / 360.0);
        }

        private bool Track(TurretPoint target)
        {
            double x = target.X - ground.X;
            double y = target.Y - ground.Y;
            if (x == 0 && y == 0) return false;
            double bearing = Math.Atan2(y, x) * (180.0 / Math.PI);
            double delta = SectorDelta(bearing, DirectionIndex);
            if (Math.Abs(delta) <= TrackingLimit) return true;

            if (TimeMs >= nextTurn)
            {
                DirectionIndex = (DirectionIndex + (delta > 0 ? 1 : 7)) % 8;
                nextTurn = TimeMs + TurnMs;
            }
            return Math.Abs(SectorDelta(bearing, DirectionIndex)) <= TrackingLimit;
        }

        private void Step(TurretPoint? target, Action<long, int, TurretPoint> emit)
        {
            if (!target.HasValue)
            {
                if (hasTarget && PhaseIndex == 1) ChangePhase(0);
                hasTarget = false;
            }
            else if (!hasTarget)
            {
                hasTarget = true;
                if (PhaseIndex == 0) phaseStart = TimeMs;
            }

            bool aligned = target.HasValue && PhaseIndex != 2 && Track(target.Value);
            if (ElapsedMs < durations[PhaseIndex]) return;
            switch (PhaseIndex)
            {
                case 0:
                    if (hasTarget) ChangePhase(1);
                    break;
                case 1:
                    if (!aligned) break;
                    ChangePhase(2);
                    ShotsFired++;
                    if (emit != null) emit(TimeMs, DirectionIndex, target.Value);
                    break;
                case 2:
                    ChangePhase(3);
                    if (target.HasValue) Track(target.Value);
                    break;
                case 3:
                    ChangePhase(0);
                    break;
            }
        }
    }
}
