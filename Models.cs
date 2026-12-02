using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace Teamora
{
    public static class Json
    {
        public static string LocalDir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Teamora");

        public static void Save<T>(string path, T obj)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            string tmp = path + ".tmp";
            for (int i = 0; ; i++)
                try
                {
                    using (var fs = new FileStream(tmp, FileMode.Create, FileAccess.Write, FileShare.None))
                        new DataContractJsonSerializer(typeof(T)).WriteObject(fs, obj);
                    File.Copy(tmp, path, true); File.Delete(tmp);
                    return;
                }
                catch (IOException) when (i < 4) { Thread.Sleep(60); }
        }

        public static T Load<T>(string path) where T : class
        {
            for (int i = 0; i < 4; i++)
            {
                try
                {
                    if (!File.Exists(path)) return null;
                    using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                        return (T)new DataContractJsonSerializer(typeof(T)).ReadObject(fs);
                }
                catch { Thread.Sleep(60); }
            }
            return null;
        }

        // empty list if the file does not exist yet, null if it exists but could not be read
        public static List<T> LoadList<T>(string path) => File.Exists(path) ? Load<List<T>>(path) : new List<T>();
    }

    // Local-only settings: shared data folder + (DPAPI-protected) API key
    [DataContract] public class ConfigData { [DataMember] public string DataDir, ApiKeyEnc; }

    public static class Config
    {
        static string FilePath => Path.Combine(Json.LocalDir, "config.json");
        static ConfigData _c;
        static ConfigData C => _c ?? (_c = Json.Load<ConfigData>(FilePath) ?? new ConfigData());

        public static string DataDir
        {
            get { return string.IsNullOrEmpty(C.DataDir) ? Json.LocalDir : C.DataDir; }
            set { C.DataDir = value; Json.Save(FilePath, C); }
        }

        public static string ApiKey
        {
            get
            {
                try { return string.IsNullOrEmpty(C.ApiKeyEnc) ? null : Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(C.ApiKeyEnc), null, DataProtectionScope.CurrentUser)); }
                catch { return null; }
            }
            set { C.ApiKeyEnc = Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(value), null, DataProtectionScope.CurrentUser)); Json.Save(FilePath, C); }
        }
    }

    public static class Res
    {
        public static Image Load(string name)
        {
            var asm = Assembly.GetExecutingAssembly();
            string res = asm.GetManifestResourceNames().FirstOrDefault(n => n.EndsWith(name, StringComparison.OrdinalIgnoreCase));
            if (res == null) return null;
            using (var s = asm.GetManifestResourceStream(res)) using (var img = Image.FromStream(s)) return new Bitmap(img);
        }
    }

    [DataContract] public class GameStat
    {
        [DataMember] public string Label;
        [DataMember] public List<double> Values = new List<double>();
    }

    [DataContract] public class Player
    {
        [DataMember] public string Name;
        [DataMember] public int Number;
        [DataMember] public string Position;
        [DataMember] public bool Starter;
        [DataMember] public List<GameStat> Stats = new List<GameStat>();
        [OnDeserialized] void Fix(StreamingContext c) { if (Stats == null) Stats = new List<GameStat>(); }
    }

    [DataContract] public class Keyframe
    {
        [DataMember] public double Time;
        [DataMember] public string Note;
        [DataMember] public string FramePath;   // file name inside the team's frames folder
        [DataMember] public List<Shape> Shapes = new List<Shape>();
        [OnDeserialized] void Fix(StreamingContext c) { if (Shapes == null) Shapes = new List<Shape>(); }
        public override string ToString() => $"{TimeSpan.FromSeconds(Time):mm\\:ss\\.f}  -  {Note}";
    }

    [DataContract] public class VideoItem
    {
        [DataMember] public string Title;
        [DataMember] public string Path;
        [DataMember] public List<Keyframe> Keyframes = new List<Keyframe>();
        [OnDeserialized] void Fix(StreamingContext c) { if (Keyframes == null) Keyframes = new List<Keyframe>(); }
        public override string ToString() => File.Exists(Path) ? Title : Title + "  (file not found on this PC)";
    }

    [DataContract] public class Marker
    {
        [DataMember] public float X;
        [DataMember] public float Y;
        [DataMember] public string Label;
        [DataMember] public string Name;
        [DataMember] public bool Own;
        public Marker Clone() => (Marker)MemberwiseClone();
    }

    public enum ShapeKind { Line, Arrow, Text }

    [DataContract] public class Shape
    {
        [DataMember] public ShapeKind Kind;
        [DataMember] public float X1, Y1, X2, Y2;
        [DataMember] public string Text;
        [DataMember] public int Argb;
        [DataMember] public bool Dashed;
        public Shape Clone() => (Shape)MemberwiseClone();
    }

    [DataContract] public class Tactic
    {
        [DataMember] public string Name;
        [DataMember] public List<Marker> Markers = new List<Marker>();
        [DataMember] public List<Shape> Shapes = new List<Shape>();
        [OnDeserialized] void Fix(StreamingContext c) { if (Shapes == null) Shapes = new List<Shape>(); }
        public override string ToString() => Name;
    }

    [DataContract] public class TeamEvent
    {
        [DataMember] public string Id;
        [DataMember] public string Title, Kind, Location, Notes;   // Kind: "Match" or "Training"
        [DataMember] public long Ticks;
        public DateTime Start => new DateTime(Ticks);
    }

    [DataContract] public class Rsvp { [DataMember] public string EventId, User, Display; [DataMember] public bool Going; }

    [DataContract] public class ChatMessage { [DataMember] public string Sender, Role, Text; [DataMember] public long Ticks; }

    public static class Chat
    {
        public static bool Append(string file, ChatMessage m)
        {
            var list = Json.LoadList<ChatMessage>(file);
            if (list == null) return false;
            list.Add(m); Json.Save(file, list);
            return true;
        }
    }

    [DataContract] public class TeamData
    {
        [DataMember] public string TeamCode;
        [DataMember] public string TeamName = "My Team";
        [DataMember] public SportType Sport;
        [DataMember] public List<Player> Players = new List<Player>();
        [DataMember] public List<VideoItem> Videos = new List<VideoItem>();
        [DataMember] public List<Tactic> Tactics = new List<Tactic>();
        [DataMember] public List<TeamEvent> Events = new List<TeamEvent>();

        [OnDeserialized] void Fix(StreamingContext c)
        {
            if (Players == null) Players = new List<Player>();
            if (Videos == null) Videos = new List<VideoItem>();
            if (Tactics == null) Tactics = new List<Tactic>();
            if (Events == null) Events = new List<TeamEvent>();
        }

        public static string DirFor(string code) => System.IO.Path.Combine(Config.DataDir, "teams", code);
        public static string FileFor(string code) => System.IO.Path.Combine(DirFor(code), "team.json");
        public string TeamFile => FileFor(TeamCode);
        public string ChatFile => System.IO.Path.Combine(DirFor(TeamCode), "chat.json");
        public string RsvpFile => System.IO.Path.Combine(DirFor(TeamCode), "rsvp.json");
        public string FramesDir => System.IO.Path.Combine(DirFor(TeamCode), "frames");

        public void Save() => Json.Save(TeamFile, this);
        public static TeamData Load(string code) => Json.Load<TeamData>(FileFor(code));
    }
}
