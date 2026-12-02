using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using static Teamora.Ui;

namespace Teamora
{
    public partial class MainForm
    {
        WmpHost player = new WmpHost { Dock = DockStyle.Fill };
        TrackBar seek = new TrackBar { Dock = DockStyle.Bottom, Minimum = 0, Maximum = 1000, TickStyle = TickStyle.None, Height = 32, BackColor = Bg };
        ComboBox cmbVideos = Dark(new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, FlatStyle = FlatStyle.Flat, Width = 360 });
        ListBox lstKeys = DarkList();
        TextBox txtNote = Dark(new TextBox { Width = 220, BorderStyle = BorderStyle.FixedSingle });
        AnnotationCanvas frameCanvas = new AnnotationCanvas { Dock = DockStyle.Fill };
        VideoItem _cur;
        bool _seeking;
        string _loadedUrl;

        string FramePathOf(Keyframe k) => string.IsNullOrEmpty(k.FramePath) ? null : System.IO.Path.Combine(_data.FramesDir, k.FramePath);

        void RefreshVideos()
        {
            string keep = _cur != null ? _cur.Path : null;
            cmbVideos.DataSource = null;
            cmbVideos.DataSource = _data.Videos;
            var m = _data.Videos.FirstOrDefault(v => v.Path == keep);
            if (m != null) cmbVideos.SelectedItem = m;
            if (_data.Videos.Count == 0) { _cur = null; RefreshKeys(); }
        }

        void RefreshKeys()
        {
            lstKeys.DataSource = null;
            lstKeys.DataSource = _cur != null ? _cur.Keyframes.OrderBy(k => k.Time).ToList() : new List<Keyframe>();
            ShowKeyframe();
        }

        string CaptureFrame()
        {
            try
            {
                var r = player.RectangleToScreen(player.ClientRectangle);
                if (r.Width < 10 || r.Height < 10) return null;
                Directory.CreateDirectory(_data.FramesDir);
                string name = Guid.NewGuid().ToString("N") + ".png";
                using (var bmp = new Bitmap(r.Width, r.Height))
                {
                    using (var g = Graphics.FromImage(bmp)) g.CopyFromScreen(r.Location, Point.Empty, r.Size);
                    bmp.Save(System.IO.Path.Combine(_data.FramesDir, name), ImageFormat.Png);
                }
                return name;
            }
            catch { return null; }
        }

        void ShowKeyframe()
        {
            var k = lstKeys.SelectedItem as Keyframe;
            Image img = null;
            string fp = k != null ? FramePathOf(k) : null;
            if (fp != null && File.Exists(fp))
                try { using (var fs = File.OpenRead(fp)) using (var tmp = Image.FromStream(fs)) img = new Bitmap(tmp); } catch { }
            var old = frameCanvas.BaseImage;
            frameCanvas.Shapes = k != null ? k.Shapes : new List<Shape>();
            frameCanvas.BaseImage = img;
            frameCanvas.Invalidate();
            if (old != null) old.Dispose();
        }

        Panel BuildVideoPage()
        {
            var page = new Panel();
            frameCanvas.ReadOnly = !IsCoach;

            var topBar = Bar();
            topBar.Controls.Add(Cap("Video library"));
            topBar.Controls.Add(cmbVideos);
            if (IsCoach)
            {
                topBar.Controls.Add(Btn("Upload video...", (s, e) =>
                {
                    using (var d = new OpenFileDialog { Filter = "Video|*.mp4;*.avi;*.wmv;*.mov;*.mkv|All files|*.*", Multiselect = true })
                    {
                        if (d.ShowDialog() != DialogResult.OK) return;
                        VideoItem last = null;
                        foreach (var f in d.FileNames)
                        {
                            last = _data.Videos.FirstOrDefault(v => v.Path == f);
                            if (last == null) { last = new VideoItem { Title = System.IO.Path.GetFileName(f), Path = f }; _data.Videos.Add(last); }
                        }
                        Save(); RefreshVideos(); cmbVideos.SelectedItem = last; player.Play();
                    }
                }));
                topBar.Controls.Add(Btn("Remove from library", (s, e) =>
                {
                    if (_cur == null) return;
                    foreach (var k in _cur.Keyframes) try { File.Delete(FramePathOf(k)); } catch { }
                    _data.Videos.Remove(_cur); player.Url = ""; _loadedUrl = null; Save(); RefreshVideos();
                }, Danger));
            }
            cmbVideos.SelectedIndexChanged += (s, e) =>
            {
                _cur = cmbVideos.SelectedItem as VideoItem;
                if (_cur != null)
                {
                    if (File.Exists(_cur.Path)) { if (_cur.Path != _loadedUrl) { player.Url = _cur.Path; _loadedUrl = _cur.Path; } }
                    else if (IsCoach) MessageBox.Show("This video file was moved or deleted:\n" + _cur.Path);
                }
                RefreshKeys();
            };

            var ctrl = Bar();
            ctrl.Dock = DockStyle.Bottom;
            ctrl.Controls.AddRange(new Control[] {
                Btn("Play", (s, e) => player.Play(), Card), Btn("Pause", (s, e) => player.Pause(), Card),
                Btn("-5s", (s, e) => player.Position = Math.Max(0, player.Position - 5), Card),
                Btn("+5s", (s, e) => player.Position += 5, Card)
            });
            if (IsCoach)
            {
                ctrl.Controls.Add(Cap("Note")); ctrl.Controls.Add(txtNote);
                ctrl.Controls.Add(Btn("Add keyframe", (s, e) =>
                {
                    if (_cur == null) { MessageBox.Show("Upload or select a video first."); return; }
                    player.Pause(); Application.DoEvents();
                    _cur.Keyframes.Add(new Keyframe { Time = player.Position, Note = txtNote.Text.Trim(), FramePath = CaptureFrame() });
                    txtNote.Clear(); Save(); RefreshKeys();
                }));
            }
            seek.MouseDown += (s, e) => _seeking = true;
            seek.MouseUp += (s, e) => _seeking = false;
            seek.Scroll += (s, e) => { double d = player.Duration; if (d > 0) player.Position = seek.Value / 1000.0 * d; };

            lstKeys.DoubleClick += (s, e) => { if (lstKeys.SelectedItem is Keyframe k) { player.Position = k.Time; player.Pause(); } };
            lstKeys.SelectedIndexChanged += (s, e) => ShowKeyframe();
            frameCanvas.ShapesChanged += (s, e) => Save();

            var side = new Panel { Dock = DockStyle.Right, Width = 440, BackColor = Bg, Padding = new Padding(16, 0, 0, 0) };
            lstKeys.Dock = DockStyle.Top; lstKeys.Height = 144;
            side.Controls.Add(frameCanvas);
            if (IsCoach)
            {
                side.Controls.Add(AnnotationBar(frameCanvas));
                var delKey = Btn("Delete keyframe", (s, e) =>
                {
                    if (!(lstKeys.SelectedItem is Keyframe k) || _cur == null) return;
                    try { File.Delete(FramePathOf(k)); } catch { }
                    _cur.Keyframes.Remove(k); Save(); RefreshKeys();
                }, Danger);
                delKey.Dock = DockStyle.Top; delKey.AutoSize = false; delKey.Height = 32;
                side.Controls.Add(delKey);
            }
            side.Controls.Add(lstKeys);
            side.Controls.Add(new Label { Text = IsCoach ? "Keyframes - double-click to jump, select to draw" : "Keyframes - double-click to jump", Dock = DockStyle.Top, Height = 26, ForeColor = Muted, BackColor = Color.Transparent });

            page.Controls.Add(player);
            page.Controls.Add(seek);
            page.Controls.Add(ctrl);
            page.Controls.Add(side);
            page.Controls.Add(topBar);
            page.Controls.Add(Title("Videos"));
            return page;
        }
    }
}
