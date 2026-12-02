using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using static Teamora.Ui;

namespace Teamora
{
    public partial class MainForm
    {
        AnnotationCanvas board = new AnnotationCanvas { Dock = DockStyle.Fill, DrawPitch = true };
        ListBox lstTactics = DarkList();
        TextBox txtTactic = Dark(new TextBox { Width = 160, BorderStyle = BorderStyle.FixedSingle });

        void RefreshTactics() { lstTactics.DataSource = null; lstTactics.DataSource = _data.Tactics; }

        static string Surname(string n) { var p = (n ?? "").Trim().Split(' '); return p[p.Length - 1]; }

        void PlaceSquad()
        {
            var starters = _data.Players.Where(p => p.Starter).ToList();
            if (starters.Count == 0) { MessageBox.Show("Mark some players as starters first (Roster tab)."); return; }
            board.Markers.RemoveAll(m => m.Own);
            var used = new Dictionary<string, int>();
            foreach (var p in starters)
            {
                var pos = _sport.Find(p.Position);
                float x = pos != null ? pos.X : 0.3f, y = pos != null ? pos.Y : 0.5f;
                string key = p.Position ?? "";
                int n; used.TryGetValue(key, out n); used[key] = n + 1;
                y = Math.Min(0.95f, y + 0.07f * n);
                board.Markers.Add(new Marker { X = x, Y = y, Own = true, Label = p.Number.ToString(), Name = Surname(p.Name) });
            }
            board.Invalidate();
        }

        void PlaceOpponents()
        {
            board.Markers.RemoveAll(m => !m.Own);
            foreach (var code in _sport.Lineup)
            {
                var pos = _sport.Find(code);
                board.Markers.Add(new Marker { X = 1 - pos.X, Y = 1 - pos.Y, Own = false, Label = "X" });
            }
            board.Invalidate();
        }

        Panel BuildTacticsPage()
        {
            var page = new Panel();
            lstTactics.DoubleClick += (s, e) =>
            {
                if (!(lstTactics.SelectedItem is Tactic t)) return;
                board.Markers = t.Markers.Select(m => m.Clone()).ToList();
                board.Shapes = t.Shapes.Select(x => x.Clone()).ToList();
                txtTactic.Text = t.Name; board.Invalidate();
            };

            var side = new Panel { Dock = DockStyle.Right, Width = 240, BackColor = Bg, Padding = new Padding(16, 0, 0, 0) };
            side.Controls.Add(lstTactics);
            if (IsCoach)
            {
                var del = Btn("Delete tactic", (s, e) =>
                {
                    if (lstTactics.SelectedItem is Tactic t) { _data.Tactics.Remove(t); Save(); RefreshTactics(); }
                }, Danger);
                del.Dock = DockStyle.Bottom; del.AutoSize = false; del.Height = 34;
                side.Controls.Add(del);
            }
            side.Controls.Add(new Label { Text = "Saved tactics - double-click to open", Dock = DockStyle.Top, Height = 26, ForeColor = Muted, BackColor = Color.Transparent });

            page.Controls.Add(board);
            page.Controls.Add(side);
            if (IsCoach)
            {
                var bar = Bar();
                bar.Controls.AddRange(new Control[] {
                    Btn("Add whole squad", (s, e) => PlaceSquad()),
                    Btn("Add opponent team", (s, e) => PlaceOpponents()),
                    Btn("Add selected player", (s, e) =>
                    {
                        var p = SelectedPlayer();
                        if (p == null) { MessageBox.Show("Select a player in the Roster tab first."); return; }
                        var pos = _sport.Find(p.Position);
                        board.Markers.Add(new Marker { X = pos != null ? pos.X : 0.3f, Y = pos != null ? pos.Y : 0.5f, Own = true, Label = p.Number.ToString(), Name = Surname(p.Name) });
                        board.Invalidate();
                    }, Card),
                    Btn("Add opponent", (s, e) => { board.Markers.Add(new Marker { X = 0.7f, Y = 0.5f, Own = false, Label = "X" }); board.Invalidate(); }, Card),
                    Btn("Clear board", (s, e) => { board.Markers.Clear(); board.Shapes.Clear(); board.Invalidate(); }, Danger),
                    Cap("Tactic name"), txtTactic,
                    Btn("Save tactic", (s, e) =>
                    {
                        string n = txtTactic.Text.Trim();
                        if (n == "") return;
                        var t = _data.Tactics.FirstOrDefault(x => x.Name == n);
                        if (t == null) { t = new Tactic { Name = n }; _data.Tactics.Add(t); }
                        t.Markers = board.Markers.Select(m => m.Clone()).ToList();
                        t.Shapes = board.Shapes.Select(x => x.Clone()).ToList();
                        Save(); RefreshTactics();
                    })
                });
                page.Controls.Add(AnnotationBar(board));
                page.Controls.Add(bar);
            }
            page.Controls.Add(Title(IsCoach ? "Tactics board" : "Team tactics"));
            return page;
        }
    }
}
