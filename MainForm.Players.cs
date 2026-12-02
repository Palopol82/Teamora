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
        DataGridView grid = new DataGridView { Dock = DockStyle.Fill };
        TextBox txtName = Dark(new TextBox { BorderStyle = BorderStyle.FixedSingle, Width = 266 });
        NumericUpDown numNo = Dark(new NumericUpDown { Minimum = 0, Maximum = 99, Width = 266 });
        ComboBox cmbPos = Dark(new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, FlatStyle = FlatStyle.Flat, Width = 266 });
        CheckBox chkStarter = new CheckBox { AutoSize = true, ForeColor = Fg, BackColor = Color.Transparent, Margin = new Padding(3, 12, 3, 8) };
        Label lblLineup = new Label { Dock = DockStyle.Top, Height = 30, ForeColor = Muted, BackColor = Color.Transparent, Font = F(10f, FontStyle.Bold) };

        Player SelectedPlayer() => grid.CurrentRow == null ? null : grid.CurrentRow.Tag as Player;
        int StarterCount() => _data.Players.Count(p => p.Starter);
        static string Fmt(double d) => d == Math.Floor(d) ? ((long)d).ToString() : d.ToString("0.#");
        static double Total(Player p, int i) => p.Stats.Sum(g => i < g.Values.Count ? g.Values[i] : 0);

        void AddCol(string name, string head, float weight, bool center)
        {
            var c = new DataGridViewTextBoxColumn { Name = name, HeaderText = head, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable };
            if (center) { c.DefaultCellStyle.Alignment = DataGridViewContentAlignment.MiddleCenter; c.HeaderCell.Style.Alignment = DataGridViewContentAlignment.MiddleCenter; }
            grid.Columns.Add(c);
        }

        void RefreshPlayers()
        {
            var sel = SelectedPlayer();
            grid.SuspendLayout();
            grid.Rows.Clear();
            foreach (var p in _data.Players.OrderByDescending(x => x.Starter).ThenBy(x => x.Number))
            {
                var vals = new List<object> { p.Number, p.Name, p.Position, p.Starter ? "Starter" : "Sub" };
                for (int i = 0; i < _sport.Stats.Length; i++) vals.Add(Fmt(Total(p, i)));
                vals.Add(p.Stats.Count);
                int r = grid.Rows.Add(vals.ToArray());
                var row = grid.Rows[r];
                row.Tag = p;
                row.Cells[3].Style.ForeColor = p.Starter ? Good : Muted;
                if (!IsCoach && string.Equals(p.Name, _user.DisplayName, StringComparison.OrdinalIgnoreCase))
                { row.DefaultCellStyle.BackColor = Color.FromArgb(28, 48, 92); row.Cells[1].Style.Font = F(10f, FontStyle.Bold); }
                if (p == sel) grid.CurrentCell = row.Cells[1];
            }
            grid.ResumeLayout();
            lblLineup.Text = $"Starting lineup {StarterCount()} / {_sport.Starters}     \u00B7     Squad {_data.Players.Count}     \u00B7     Stats are totals over all imported games";
        }

        static bool SameName(string a, string b)
        {
            if (string.IsNullOrWhiteSpace(a) || string.IsNullOrWhiteSpace(b)) return false;
            a = a.Trim().ToLowerInvariant(); b = b.Trim().ToLowerInvariant();
            return a == b || (b.Length > 2 && a.Contains(b)) || (a.Length > 2 && b.Contains(a));
        }

        async void ImportStats()
        {
            if (_data.Players.Count == 0) { MessageBox.Show("Add players to the roster first."); return; }
            string key = Config.ApiKey;
            if (string.IsNullOrEmpty(key))
            {
                key = Prompt.Ask("Enter your Anthropic API key", true);
                if (string.IsNullOrWhiteSpace(key)) return;
                Config.ApiKey = key.Trim(); key = key.Trim();
            }
            string file;
            using (var d = new OpenFileDialog { Filter = "Pictures|*.png;*.jpg;*.jpeg;*.bmp", Title = "Pick a picture of the game stats" })
            { if (d.ShowDialog() != DialogResult.OK) return; file = d.FileName; }
            string label = Prompt.Ask("Name this game (e.g. vs Slavia, 12 Nov)");
            if (string.IsNullOrWhiteSpace(label)) label = DateTime.Now.ToString("d MMM yyyy");

            UseWaitCursor = true;
            try
            {
                var rows = await StatsImporter.ReadAsync(file, _data, _sport, key);
                var matched = new List<KeyValuePair<Player, ImportRow>>();
                var missed = new List<string>();
                foreach (var r in rows)
                {
                    var p = _data.Players.FirstOrDefault(x => r.number >= 0 && x.Number == r.number) ?? _data.Players.FirstOrDefault(x => SameName(x.Name, r.name));
                    if (p != null && matched.All(m => m.Key != p)) matched.Add(new KeyValuePair<Player, ImportRow>(p, r));
                    else missed.Add($"#{r.number} {r.name}");
                }
                string msg = $"Read {rows.Count} rows from the picture.\n\nMatched to your roster: {matched.Count}\n" +
                             string.Join("\n", matched.Select(m => $"  #{m.Key.Number} {m.Key.Name}  <-  {m.Value.name}"));
                if (missed.Count > 0) msg += $"\n\nNot matched (skipped): {string.Join(", ", missed)}";
                msg += "\n\nSave these stats as \"" + label + "\"?";
                if (matched.Count == 0 || MessageBox.Show(msg, "Import stats", MessageBoxButtons.YesNo) != DialogResult.Yes) return;
                foreach (var m in matched)
                {
                    var v = (m.Value.values ?? new List<double>()).Take(_sport.Stats.Length).ToList();
                    while (v.Count < _sport.Stats.Length) v.Add(0);
                    m.Key.Stats.Add(new GameStat { Label = label, Values = v });
                }
                Save(); RefreshPlayers();
            }
            catch (Exception ex) { MessageBox.Show("Could not read the picture:\n" + ex.Message); }
            finally { UseWaitCursor = false; }
        }

        Panel BuildPlayersPage()
        {
            var page = new Panel();
            StyleGrid(grid);
            AddCol("no", "#", 6, true); AddCol("name", "Player", 24, false); AddCol("pos", "Pos", 8, true); AddCol("st", "Status", 10, true);
            foreach (var s in _sport.Stats) AddCol("s_" + s, s, 8, true);
            AddCol("gp", "GP", 6, true);

            var right = new Panel { Dock = DockStyle.Fill, BackColor = Bg };
            right.Controls.Add(grid);
            if (IsCoach)
            {
                var tb = Bar();
                tb.Controls.AddRange(new Control[] {
                    Btn("Import stats from picture", (s, e) => ImportStats()),
                    Btn("API key", (s, e) => { var k = Prompt.Ask("Anthropic API key", true); if (!string.IsNullOrWhiteSpace(k)) Config.ApiKey = k.Trim(); }, Card),
                    Btn("Toggle starter", (s, e) =>
                    {
                        var p = SelectedPlayer(); if (p == null) return;
                        if (!p.Starter && StarterCount() >= _sport.Starters) { MessageBox.Show($"The starting lineup is full ({_sport.Starters})."); return; }
                        p.Starter = !p.Starter; Save(); RefreshPlayers();
                    }, Card),
                    Btn("Apply position", (s, e) => { var p = SelectedPlayer(); if (p != null) { p.Position = ((Pos)cmbPos.SelectedItem).Code; Save(); RefreshPlayers(); } }, Card),
                    Btn("Clear stats", (s, e) =>
                    {
                        var p = SelectedPlayer();
                        if (p != null && MessageBox.Show("Delete all stats of " + p.Name + "?", "Clear stats", MessageBoxButtons.YesNo) == DialogResult.Yes) { p.Stats.Clear(); Save(); RefreshPlayers(); }
                    }, Card),
                    Btn("Remove player", (s, e) => { var p = SelectedPlayer(); if (p != null) { _data.Players.Remove(p); Save(); RefreshPlayers(); } }, Danger)
                });
                right.Controls.Add(tb);
            }
            right.Controls.Add(lblLineup);
            right.Padding = new Padding(IsCoach ? 16 : 0, 0, 0, 0);
            page.Controls.Add(right);

            if (IsCoach)
            {
                cmbPos.Items.AddRange(_sport.Positions); cmbPos.SelectedIndex = 0;
                chkStarter.Text = $"Part of the starting {_sport.Starters}";
                var flow = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, BackColor = Surface };
                flow.Controls.AddRange(new Control[] {
                    Cap("Name"), txtName, Cap("Number"), numNo, Cap("Position"), cmbPos, chkStarter,
                    FormBtn("Add player", (s, e) =>
                    {
                        if (string.IsNullOrWhiteSpace(txtName.Text)) return;
                        bool st = chkStarter.Checked;
                        if (st && StarterCount() >= _sport.Starters) { MessageBox.Show($"The starting lineup is full ({_sport.Starters}). Added as a substitute."); st = false; }
                        _data.Players.Add(new Player { Name = txtName.Text.Trim(), Number = (int)numNo.Value, Position = ((Pos)cmbPos.SelectedItem).Code, Starter = st });
                        txtName.Clear(); chkStarter.Checked = false; Save(); RefreshPlayers();
                    }),
                    Cap("Tip: select a player in the table, pick a position here and press \"Apply position\".")
                });
                flow.Controls[flow.Controls.Count - 1].MaximumSize = new Size(266, 0);
                var form = new CardPanel { Dock = DockStyle.Left, Width = 300 };
                form.Controls.Add(flow);
                page.Controls.Add(form);
            }
            page.Controls.Add(Title(IsCoach ? "Roster & stats" : "Team roster & stats"));
            return page;
        }
    }
}
