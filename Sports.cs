using System.Linq;

namespace Teamora
{
    public enum SportType { Football, Basketball, Volleyball }

    // Preset position with its default spot on the court (own team on the left, attacking right)
    public class Pos
    {
        public string Code, Name;
        public float X, Y;
        public override string ToString() => Code + " - " + Name;
    }

    public class SportInfo
    {
        public SportType Type;
        public int Starters;
        public Pos[] Positions;
        public string[] Lineup;
        public string[] Stats;     // stat columns tracked for this sport   // default starting lineup (used for the mirrored opponent team)

        public Pos Find(string code) => Positions.FirstOrDefault(p => p.Code == code);
        static Pos P(string c, string n, float x, float y) => new Pos { Code = c, Name = n, X = x, Y = y };

        public static SportInfo Get(SportType t)
        {
            switch (t)
            {
                case SportType.Basketball:
                    return new SportInfo
                    {
                        Type = t, Starters = 5,
                        Positions = new[] {
                            P("PG", "Point Guard", 0.58f, 0.50f), P("SG", "Shooting Guard", 0.68f, 0.84f),
                            P("SF", "Small Forward", 0.68f, 0.16f), P("PF", "Power Forward", 0.78f, 0.70f),
                            P("C", "Center", 0.86f, 0.40f) },
                        Lineup = new[] { "PG", "SG", "SF", "PF", "C" },
                        Stats = new[] { "PTS", "REB", "AST", "STL", "BLK", "TO", "MIN" }
                    };
                case SportType.Volleyball:
                    return new SportInfo
                    {
                        Type = t, Starters = 6,
                        Positions = new[] {
                            P("S", "Setter", 0.42f, 0.80f), P("OH1", "Outside Hitter (front)", 0.42f, 0.20f),
                            P("MB1", "Middle Blocker (front)", 0.42f, 0.50f), P("OPP", "Opposite", 0.14f, 0.80f),
                            P("OH2", "Outside Hitter (back)", 0.14f, 0.20f), P("MB2", "Middle Blocker (back)", 0.14f, 0.50f),
                            P("L", "Libero", 0.14f, 0.50f) },
                        Lineup = new[] { "S", "OH1", "MB1", "OPP", "OH2", "L" },
                        Stats = new[] { "PTS", "Kills", "Aces", "Blocks", "Digs", "Assists" }
                    };
                default:
                    return new SportInfo
                    {
                        Type = SportType.Football, Starters = 11,
                        Positions = new[] {
                            P("GK", "Goalkeeper", 0.06f, 0.50f), P("LB", "Left Back", 0.20f, 0.12f),
                            P("LCB", "Left Center Back", 0.20f, 0.37f), P("CB", "Center Back", 0.18f, 0.50f),
                            P("RCB", "Right Center Back", 0.20f, 0.63f), P("RB", "Right Back", 0.20f, 0.88f),
                            P("CDM", "Defensive Midfielder", 0.34f, 0.50f), P("LM", "Left Midfielder", 0.45f, 0.12f),
                            P("LCM", "Left Central Midfielder", 0.42f, 0.33f), P("CM", "Central Midfielder", 0.44f, 0.50f),
                            P("RCM", "Right Central Midfielder", 0.42f, 0.67f), P("RM", "Right Midfielder", 0.45f, 0.88f),
                            P("CAM", "Attacking Midfielder", 0.52f, 0.50f), P("LW", "Left Winger", 0.58f, 0.14f),
                            P("RW", "Right Winger", 0.58f, 0.86f), P("ST", "Striker", 0.64f, 0.50f) },
                        Lineup = new[] { "GK", "LB", "LCB", "RCB", "RB", "CDM", "LCM", "RCM", "LW", "ST", "RW" },
                        Stats = new[] { "Goals", "Assists", "Shots", "Yellow", "Red", "Minutes" }
                    };
            }
        }
    }
}
