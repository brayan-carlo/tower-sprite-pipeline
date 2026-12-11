using System;

namespace TowerSpritePipeline
{
    // Samples are relative to the instant of release, in package pixels and milliseconds.
    public sealed class TurretFlight
    {
        public TurretPoint Origin { get; private set; }
        public TurretPoint Target { get; private set; }
        public TurretPoint Control { get; private set; }
        public double TravelMs { get; private set; }
        public double LifetimeMs { get; private set; }
        private readonly double initialAngle;
        private readonly double initialScale;
        private readonly double extraLift;

        public TurretFlight(TurretPoint origin, TurretPoint target, int direction, int extent,
                           bool rotates, bool hasAngle, double angle, double horizontalScale, double arc)
        {
            if (extent <= 0) throw new ArgumentOutOfRangeException("extent");
            Origin = origin;
            Target = target;
            initialScale = horizontalScale;
            double dx = target.X - origin.X;
            double dy = target.Y - origin.Y;
            double distance = Math.Sqrt(dx * dx + dy * dy);
            double speed = extent / 290.0;
            double directionRadians = direction * Math.PI / 4.0;
            double ux = distance > 0 ? dx / distance : Math.Cos(directionRadians);
            double uy = distance > 0 ? dy / distance : Math.Sin(directionRadians);
            initialAngle = Math.Atan2(uy, ux) * 180.0 / Math.PI;
            TravelMs = Math.Max(1.0, distance / speed);
            Control = new TurretPoint(origin.X + dx / 2, origin.Y + dy / 2 - 2 * arc);
            if (rotates && hasAngle)
            {
                initialAngle = angle;
                double heading = angle * Math.PI / 180.0;
                double reach = Math.Min(distance * .8, Math.Max(extent * .10, distance * .35));
                Control = new TurretPoint(origin.X + reach * Math.Cos(heading), origin.Y + reach * Math.Sin(heading));
                TravelMs = Math.Max(250.0, TravelMs);
                extraLift = arc;
            }
            LifetimeMs = TravelMs + extent * .55 / speed;
        }

        private TurretPoint Tangent(double u)
        {
            double v = 1.0 - u;
            double x = 2 * (v * (Control.X - Origin.X) + u * (Target.X - Control.X));
            double y = 2 * (v * (Control.Y - Origin.Y) + u * (Target.Y - Control.Y));
            return new TurretPoint(x, y - 32 * extraLift * u * v * (1 - 2 * u));
        }

        public TurretPoint Position(double ageMs)
        {
            double u = Math.Max(0.0, ageMs / TravelMs);
            if (u >= 1)
            {
                TurretPoint endTangent = Tangent(1);
                return new TurretPoint(Target.X + (u - 1) * endTangent.X, Target.Y + (u - 1) * endTangent.Y);
            }
            double v = 1.0 - u;
            double liftFactor = 4 * u * v;
            return new TurretPoint(v*v*Origin.X + 2*v*u*Control.X + u*u*Target.X,
                                   v*v*Origin.Y + 2*v*u*Control.Y + u*u*Target.Y - extraLift*liftFactor*liftFactor);
        }

        public double Angle(double ageMs)
        {
            double u = Math.Max(0.0, Math.Min(1.0, ageMs / TravelMs));
            if (u == 0) return initialAngle;
            TurretPoint tangent = Tangent(u);
            if (tangent.X == 0 && tangent.Y == 0) return initialAngle;
            return Math.Atan2(tangent.Y, tangent.X) * (180.0 / Math.PI);
        }

        public double Scale(double ageMs)
        {
            double u = Math.Max(0.0, Math.Min(1.0, ageMs / TravelMs));
            double blend = u*u*(3 - 2*u);
            return initialScale + (1.0 - initialScale)*blend;
        }
    }
}
