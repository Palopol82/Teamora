using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Security.Cryptography;
using System.Windows.Forms;
using static Teamora.Ui;

namespace Teamora
{
    [DataContract] public class UserRecord
    {
        [DataMember] public string Username, Salt, Hash, Role, DisplayName, TeamCode;   // Role: "Coach" or "Player"
    }

    public static class UserStore
    {
        static string FilePath => Path.Combine(Config.DataDir, "users.json");
        static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

        static string Hash(string pw, byte[] salt)
        {
            using (var k = new Rfc2898DeriveBytes(pw, salt, 20000)) return Convert.ToBase64String(k.GetBytes(32));
        }

        static string NewCode()
        {
            const string A = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
            var b = new byte[6];
            using (var r = new RNGCryptoServiceProvider()) r.GetBytes(b);
            return new string(b.Select(x => A[x % A.Length]).ToArray());
        }

        public static UserRecord Login(string user, string pw)
        {
            var all = Json.LoadList<UserRecord>(FilePath) ?? new List<UserRecord>();
            var r = all.FirstOrDefault(x => Same(x.Username, user));
            return r != null && Hash(pw, Convert.FromBase64String(r.Salt)) == r.Hash ? r : null;
        }

        // Coach creates a team (and its join code); Player joins an existing team by code. Returns an error or null.
        public static string Register(string user, string pw, string role, string teamName, SportType sport, string display, string code, out UserRecord rec)
        {
            rec = null;
            var all = Json.LoadList<UserRecord>(FilePath);
            if (all == null) return "Could not read the accounts file, try again.";
            if (all.Any(x => Same(x.Username, user))) return "That username is already taken.";
            if (role == "Coach")
            {
                code = NewCode();
                new TeamData { TeamCode = code, TeamName = teamName, Sport = sport }.Save();
                display = user;
            }
            else
            {
                code = (code ?? "").Trim().ToUpperInvariant();
                if (!File.Exists(TeamData.FileFor(code))) return "No team found with that code. Ask your coach for it.";
            }
            var salt = new byte[16];
            using (var rng = new RNGCryptoServiceProvider()) rng.GetBytes(salt);
            rec = new UserRecord { Username = user, Salt = Convert.ToBase64String(salt), Hash = Hash(pw, salt), Role = role, DisplayName = display, TeamCode = code };
            all.Add(rec);
            Json.Save(FilePath, all);
            return null;
        }
    }

    public class LoginForm : Form
    {
        public UserRecord User;

        TextBox txtUser = Field(false), txtPass = Field(true), txtPass2 = Field(true), txtTeam = Field(false), txtDisplay = Field(false), txtCode = Field(false);
        RadioButton rbCoach, rbPlayer;
        RadioButton[] sportBtns;
        FlowLayoutPanel card;
        Control[] regBoth, regCoach, regPlayer;
        Label lblTitle, lblErr, lblFolder;
        Button btn;
        LinkLabel lnk, lnkFolder;
        bool _reg;

        static TextBox Field(bool pw) => new TextBox { Width = 300, BackColor = Card, ForeColor = Fg, BorderStyle = BorderStyle.FixedSingle, UseSystemPasswordChar = pw, Font = F(11) };

        static RadioButton Seg(string text, int w) 
        {
            var r = new RadioButton { Text = text, Appearance = Appearance.Button, AutoSize = false, Size = new Size(w, 36), Margin = new Padding(2), FlatStyle = FlatStyle.Flat, ForeColor = Fg, BackColor = Card, TextAlign = ContentAlignment.MiddleCenter, Cursor = Cursors.Hand };
            r.FlatAppearance.BorderSize = 0; r.FlatAppearance.CheckedBackColor = Accent;
            return r;
        }

        public LoginForm()
        {
            Text = "Teamora";
            ClientSize = new Size(440, 820);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            Font = F();
            DoubleBuffered = true;
            BackColor = Bg;
            BackgroundImage = Res.Load("background.png");
            BackgroundImageLayout = ImageLayout.Stretch;

            var logo = new PictureBox { Image = Res.Load("logo.png"), SizeMode = PictureBoxSizeMode.Zoom, Dock = DockStyle.Top, Height = 140, BackColor = Color.Transparent };
            lblTitle = new Label { AutoSize = true, Font = F(16, FontStyle.Bold), ForeColor = Fg, BackColor = Color.Transparent };

            rbCoach = Seg("Coach", 146); rbPlayer = Seg("Player", 146); rbCoach.Checked = true;
            rbCoach.CheckedChanged += (s, e) => UpdateView();
            var roleFlow = new FlowLayoutPanel { AutoSize = true, BackColor = Color.Transparent, Margin = new Padding(0, 6, 0, 0) };
            roleFlow.Controls.AddRange(new Control[] { rbCoach, rbPlayer });

            sportBtns = new[] { SportType.Football, SportType.Basketball, SportType.Volleyball }.Select(t => { var r = Seg(t.ToString(), 94); r.Tag = t; return r; }).ToArray();
            var sportFlow = new FlowLayoutPanel { AutoSize = true, BackColor = Color.Transparent, Margin = new Padding(0) };
            sportFlow.Controls.AddRange(sportBtns);

            regBoth = new Control[] { Cap("Confirm password"), txtPass2 };
            regCoach = new Control[] { Cap("Team name"), txtTeam, Cap("Your sport"), sportFlow };
            regPlayer = new Control[] { Cap("Your name (as on the roster)"), txtDisplay, Cap("Team code (from your coach)"), txtCode };

            lblErr = new Label { AutoSize = false, Size = new Size(300, 38), ForeColor = Color.Salmon, BackColor = Color.Transparent, Margin = new Padding(3, 10, 3, 0) };
            btn = new Button { Size = new Size(300, 42), FlatStyle = FlatStyle.Flat, BackColor = Accent, ForeColor = Fg, Font = F(11, FontStyle.Bold), Cursor = Cursors.Hand };
            btn.FlatAppearance.BorderSize = 0;
            btn.Click += (s, e) => Submit();
            lnk = new LinkLabel { AutoSize = true, LinkColor = Color.LightSkyBlue, ActiveLinkColor = Fg, BackColor = Color.Transparent, Margin = new Padding(3, 12, 3, 0) };
            lnk.Click += (s, e) => { _reg = !_reg; UpdateView(); };

            lnkFolder = new LinkLabel { Text = "Change shared data folder", AutoSize = true, LinkColor = Color.LightSkyBlue, BackColor = Color.Transparent, Margin = new Padding(3, 16, 3, 0) };
            lblFolder = new Label { AutoSize = false, Size = new Size(300, 20), ForeColor = Muted, BackColor = Color.Transparent, AutoEllipsis = true, Font = F(8) };
            lnkFolder.Click += (s, e) =>
            {
                using (var d = new FolderBrowserDialog { Description = "Pick the folder where Teamora stores accounts and team data. Put it in a shared/synced folder so the coach and players see the same data." })
                    if (d.ShowDialog() == DialogResult.OK) { Config.DataDir = d.SelectedPath; lblFolder.Text = Config.DataDir; }
            };
            lblFolder.Text = Config.DataDir;

            card = new FlowLayoutPanel
            {
                FlowDirection = FlowDirection.TopDown, WrapContents = false, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                BackColor = Color.FromArgb(235, 11, 18, 32), Padding = new Padding(20), Top = 150
            };
            card.Controls.AddRange(new Control[] { lblTitle, roleFlow, Cap("Username"), txtUser, Cap("Password"), txtPass });
            card.Controls.AddRange(regBoth); card.Controls.AddRange(regCoach); card.Controls.AddRange(regPlayer);
            card.Controls.AddRange(new Control[] { lblErr, btn, lnk, lnkFolder, lblFolder });
            Controls.Add(card);
            Controls.Add(logo);
            AcceptButton = btn;
            UpdateView();
        }

        void UpdateView()
        {
            bool coach = rbCoach.Checked;
            foreach (var c in regBoth) c.Visible = _reg;
            foreach (var c in regCoach) c.Visible = _reg && coach;
            foreach (var c in regPlayer) c.Visible = _reg && !coach;
            lblTitle.Text = _reg ? (coach ? "Create a coach account" : "Join your team") : "Welcome back";
            btn.Text = _reg ? "Create account" : "Log in as " + (coach ? "coach" : "player");
            lnk.Text = _reg ? "Already have an account? Log in" : "No account yet? Register";
            lblErr.Text = "";
            card.PerformLayout();
            card.Left = (ClientSize.Width - card.Width) / 2;
        }

        void Err(string m) => lblErr.Text = m;

        void Submit()
        {
            string u = txtUser.Text.Trim(), pw = txtPass.Text, role = rbCoach.Checked ? "Coach" : "Player";
            if (!_reg)
            {
                var r = UserStore.Login(u, pw);
                if (r == null) { Err("Wrong username or password."); return; }
                if (r.Role != role) { Err($"This is a {r.Role.ToLower()} account - switch the selector above."); return; }
                User = r; DialogResult = DialogResult.OK;
                return;
            }
            if (u.Length < 3 || !u.All(ch => char.IsLetterOrDigit(ch) || ch == '_' || ch == '-')) { Err("Username: 3+ characters (letters, digits, _ or -)."); return; }
            if (pw.Length < 6) { Err("Password must have at least 6 characters."); return; }
            if (pw != txtPass2.Text) { Err("Passwords do not match."); return; }
            SportType sport = SportType.Football; string team = null, display = null;
            if (role == "Coach")
            {
                var sel = sportBtns.FirstOrDefault(b => b.Checked);
                if (sel == null) { Err("Please choose your sport."); return; }
                sport = (SportType)sel.Tag;
                team = string.IsNullOrWhiteSpace(txtTeam.Text) ? u + "'s team" : txtTeam.Text.Trim();
            }
            else
            {
                display = txtDisplay.Text.Trim();
                if (display.Length < 2) { Err("Please enter your name."); return; }
            }
            UserRecord rec;
            string error = UserStore.Register(u, pw, role, team, sport, display, txtCode.Text, out rec);
            if (error != null) { Err(error); return; }
            User = rec; DialogResult = DialogResult.OK;
        }
    }
}
