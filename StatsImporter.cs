using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading.Tasks;

namespace Teamora
{
    [DataContract] public class ImportRow
    {
        [DataMember(Name = "number")] public int number;
        [DataMember(Name = "name")] public string name;
        [DataMember(Name = "values")] public List<double> values;
    }
    [DataContract] class ApiBlock { [DataMember(Name = "type")] public string type; [DataMember(Name = "text")] public string text; }
    [DataContract] class ApiResp { [DataMember(Name = "content")] public List<ApiBlock> content; }

    // Sends a photo/screenshot of a stats sheet to the Claude API and gets one row of numbers per player back.
    public static class StatsImporter
    {
        static readonly HttpClient Http = new HttpClient { Timeout = TimeSpan.FromSeconds(120) };
        const string Model = "claude-sonnet-5-5";

        static T Parse<T>(string s) =>
            (T)new DataContractJsonSerializer(typeof(T)).ReadObject(new MemoryStream(Encoding.UTF8.GetBytes(s)));

        static string Esc(string s) =>
            s.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "").Replace("\n", "\\n").Replace("\t", " ");

        static byte[] Jpeg(string path)
        {
            using (var src = Image.FromFile(path))
            {
                float k = Math.Min(1f, 1800f / Math.Max(src.Width, src.Height));
                int w = Math.Max(1, (int)(src.Width * k)), h = Math.Max(1, (int)(src.Height * k));
                using (var bmp = new Bitmap(w, h))
                using (var g = Graphics.FromImage(bmp))
                {
                    g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                    g.Clear(Color.White); g.DrawImage(src, 0, 0, w, h);
                    using (var ms = new MemoryStream()) { bmp.Save(ms, ImageFormat.Jpeg); return ms.ToArray(); }
                }
            }
        }

        public static async Task<List<ImportRow>> ReadAsync(string imagePath, TeamData team, SportInfo sport, string apiKey)
        {
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            string b64 = Convert.ToBase64String(Jpeg(imagePath));
            string roster = string.Join("; ", team.Players.Select(p => $"#{p.Number} {p.Name}"));
            string prompt =
                $"This image is a {sport.Type.ToString().ToLower()} game statistics sheet. Read every player row. " +
                "Reply with ONLY a JSON array, no commentary and no code fences. Each element: " +
                "{\"number\": <jersey number, or -1 if not shown>, \"name\": \"<name as printed>\", \"values\": [<numbers in exactly this order: " +
                string.Join(", ", sport.Stats) + ">]}. Use 0 for any stat that is missing or not shown. " +
                "Convert minutes like 32:15 to 32. Our roster, to help you read names and numbers: " + roster + ".";
            string body = "{\"model\":\"" + Model + "\",\"max_tokens\":4000,\"messages\":[{\"role\":\"user\",\"content\":[" +
                "{\"type\":\"image\",\"source\":{\"type\":\"base64\",\"media_type\":\"image/jpeg\",\"data\":\"" + b64 + "\"}}," +
                "{\"type\":\"text\",\"text\":\"" + Esc(prompt) + "\"}]}]}";

            using (var req = new HttpRequestMessage(HttpMethod.Post, "https://api.anthropic.com/v1/messages"))
            {
                req.Headers.Add("x-api-key", apiKey);
                req.Headers.Add("anthropic-version", "2023-06-01");
                req.Content = new StringContent(body, Encoding.UTF8, "application/json");
                var resp = await Http.SendAsync(req).ConfigureAwait(false);
                string json = await resp.Content.ReadAsStringAsync().ConfigureAwait(false);
                if (!resp.IsSuccessStatusCode)
                    throw new Exception("API error " + (int)resp.StatusCode + ": " + (json.Length > 300 ? json.Substring(0, 300) : json));
                string text = string.Concat(Parse<ApiResp>(json).content.Where(c => c.type == "text").Select(c => c.text));
                int a = text.IndexOf('['), z = text.LastIndexOf(']');
                if (a < 0 || z < a) throw new Exception("Could not find a stats table in the picture.");
                return Parse<List<ImportRow>>(text.Substring(a, z - a + 1));
            }
        }
    }
}
