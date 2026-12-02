using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using static Teamora.Ui;

namespace Teamora
{
    // Shell: sidebar navigation, polling for shared changes, helpers. Pages live in MainForm.*.cs
    public partial class MainForm : Form
    {
        readonly UserRecord _user;
        TeamData _data;
        readonly SportInfo _sport;
        readonly bool IsCoach;
        public bool LoggedOut;
        Panel[] _pages; Button[] _navBtns;
        DateTime _teamStamp;

        public MainForm(UserRecord user)
        {
            _user = user;
            IsCoach = user.Role == "Coach";
            _data = TeamData.Load(user.TeamCode) ?? new TeamData { TeamCode = user.TeamCode };
            _sport = SportInfo.Get(_data.Sport);
            _teamStamp = File.GetLastWriteTimeUtc(_data.TeamFile);
            board.Court = _sport.Type;
            board.ReadOnly = !IsCoach;

            Text = $"Teamora - {_data.TeamName}";
            Font = F();
            Size = new Size(1360, 820);
            MinimumSize = new Size(1150, 700);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Bg;
            DoubleBuffered = true;
            SuspendLayout();

            _pages = new[] { BuildPlayersPage(), BuildVideoPage(), BuildTacticsPage(), BuildSchedulePage(), BuildChatPage() };
            var content = new Panel { Dock = DockStyle.Fill, BackColor = Bg, Padding = new Padding(24, 14, 24, 14) };
            foreach (var p in _pages) { p.Dock = DockStyle.Fill; p.BackColor = Bg; p.Visible = false; content.Controls.Add(p); }

            var side = new Panel { Dock = DockStyle.Left, Width = 232, BackColor = Ui.Side };
            var nav = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, BackColor = Ui.Side, Padding = new Padding(12, 12, 0, 0) };
            string[] names = { "Roster & stats", "Videos", "Tactics", "Schedule", "Team chat" };
            _navBtns = new Button[names.Length];
            for (int i = 0; i < names.Length; i++)
            {
                int idx = i;
                var b = Btn(names[i], (s, e) => ShowPage(idx), Ui.Side);
                b.AutoSize = false; b.Size = new Size(208, 42); b.TextAlign = ContentAlignment.MiddleLeft;
                b.Padding = new Padding(14, 0, 0, 0); b.Font = F(10.5f, FontStyle.Bold); b.Margin = new Padding(0, 0, 0, 4);
                _navBtns[i] = b; nav.Controls.Add(b);
            }
            var account = new Panel { Dock = DockStyle.Bottom, Height = 140, BackColor = Ui.Side, Padding = new Padding(14, 8, 14, 14) };
            var logout = Btn("Log out", (s, e) => { LoggedOut = true; Close(); }, Card);
            logout.AutoSize = false; logout.Dock = DockStyle.Bottom; logout.Height = 34;
            string info = $"{user.DisplayName}\n{user.Role}  \u00B7  {_sport.Type}\n{_data.TeamName}" + (IsCoach ? $"\nTeam code: {user.TeamCode}" : "");
            account.Controls.Add(new Label { Dock = DockStyle.Fill, ForeColor = Muted, BackColor = Ui.Side, Text = info });
            account.Controls.Add(logout);
            side.Controls.Add(nav);
            side.Controls.Add(account);
            side.Controls.Add(new PictureBox { Image = Res.Load("logo.png"), SizeMode = PictureBoxSizeMode.Zoom, Dock = DockStyle.Top, Height = 100, BackColor = Ui.Side, Padding = new Padding(12) });

            Controls.Add(content);
            Controls.Add(side);
            ResumeLayout();

            var seekTimer = new Timer { Interval = 400 };
            seekTimer.Tick += (s, e) =>
            {
                if (!_pages[1].Visible || _seeking) return;
                double d = player.Duration;
                if (d > 0) seek.Value = Math.Max(0, Math.Min(1000, (int)(player.Position / d * 1000)));
            };
            seekTimer.Start();
            var pollTimer = new Timer { Interval = 2500 };
            pollTimer.Tick += (s, e) => Poll();
            pollTimer.Start();

            Load += (s, e) => { RefreshPlayers(); RefreshTactics(); RefreshVideos(); RefreshSchedule(); PollChat(); ShowPage(0); };
            FormClosing += (s, e) => { if (IsCoach) _data.Save(); };
        }

        void ShowPage(int i)
        {
            for (int k = 0; k < _pages.Length; k++) { _pages[k].Visible = k == i; _navBtns[k].BackColor = k == i ? Accent : Ui.Side; }
            if (i == 3) RefreshSchedule();
        }

        void Save() { if (IsCoach) _data.Save(); }

        // Chat for everyone; players also pick up changes the coach saved (roster, stats, tactics, schedule, videos).
        DateTime _rsvpStamp;
        void Poll()
        {
            PollChat();
            string rf = _data.RsvpFile;
            if (File.Exists(rf))
            {
                var t = File.GetLastWriteTimeUtc(rf);
                if (t != _rsvpStamp) { _rsvpStamp = t; RefreshSchedule(); }
            }
            if (IsCoach) return;
            var st = File.GetLastWriteTimeUtc(_data.TeamFile);
            if (st == _teamStamp) return;
            var d = TeamData.Load(_user.TeamCode);
            if (d == null) return;
            _teamStamp = st; _data = d;
            RefreshPlayers(); RefreshTactics(); RefreshVideos(); RefreshSchedule();
        }

        // Drawing toolbar shared by the tactical board and the keyframe editor
        FlowLayoutPanel AnnotationBar(AnnotationCanvas c)
        {
            var bar = Bar();
            RadioButton ToolBtn(string text, Tool t, bool on)
            {
                var r = new RadioButton { Text = text, Appearance = Appearance.Button, AutoSize = true, FlatStyle = FlatStyle.Flat, ForeColor = Fg, BackColor = Card, Checked = on, Margin = new Padding(3), Padding = new Padding(8, 3, 8, 3), Cursor = Cursors.Hand };
                r.FlatAppearance.BorderSize = 0;
                r.FlatAppearance.CheckedBackColor = Accent;
                r.CheckedChanged += (s, e) => { if (r.Checked) c.CurrentTool = t; };
                return r;
            }
            var dash = new CheckBox { Text = "Dashed", AutoSize = true, ForeColor = Fg, BackColor = Color.Transparent, Margin = new Padding(8, 8, 3, 0) };
            dash.CheckedChanged += (s, e) => c.Dashed = dash.Checked;
            var col = Btn("Color", null);
            col.ForeColor = Color.Black; col.BackColor = c.PenColor;
            col.Click += (s, e) =>
            {
                using (var d = new ColorDialog { Color = c.PenColor })
                    if (d.ShowDialog() == DialogResult.OK) { c.PenColor = d.Color; col.BackColor = d.Color; }
            };
            bar.Controls.AddRange(new Control[] {
                ToolBtn("Select", Teamora.Tool.Select, true), ToolBtn("Line", Teamora.Tool.Line, false),
                ToolBtn("Arrow", Teamora.Tool.Arrow, false), ToolBtn("Text", Teamora.Tool.Text, false),
                dash, col,
                Btn("Undo", (s, e) => { if (c.Shapes.Count > 0) { c.Shapes.RemoveAt(c.Shapes.Count - 1); c.NotifyChanged(); } }, Card),
                Btn("Clear", (s, e) => { c.Shapes.Clear(); c.NotifyChanged(); }, Card)
            });
            return bar;
        }
    }
}
