using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

namespace Teamora
{
    public enum Tool { Select, Line, Arrow, Text }

    // One canvas used for both the tactical board (pitch + player tokens) and keyframe stills.
    public class AnnotationCanvas : Control
    {
        public List<Marker> Markers = new List<Marker>();
        public List<Shape> Shapes = new List<Shape>();
        public bool DrawPitch;
        public bool ReadOnly;
        public SportType Court;
        public Color PenColor = Color.Gold;
        public bool Dashed;
        public event EventHandler ShapesChanged;

        Tool _tool = Tool.Select;
        public Tool CurrentTool { get => _tool; set { _tool = value; Cursor = value == Tool.Select ? Cursors.Default : Cursors.Cross; } }

        Image _img;
        public Image BaseImage { get => _img; set { _img = value; Invalidate(); } }

        Marker _dragM; Shape _dragS, _temp; PointF _last;
        const int R = 16;

        public AnnotationCanvas() { DoubleBuffered = true; ResizeRedraw = true; BackColor = Color.FromArgb(8, 18, 40); }

        public void NotifyChanged() { Invalidate(); ShapesChanged?.Invoke(this, EventArgs.Empty); }

        // ---- geometry: all shapes are stored relative to Area ----
        RectangleF Area
        {
            get
            {
                if (_img == null) return ClientRectangle;
                float s = Math.Min(Width / (float)_img.Width, Height / (float)_img.Height);
                float w = _img.Width * s, h = _img.Height * s;
                return new RectangleF((Width - w) / 2, (Height - h) / 2, w, h);
            }
        }
        PointF ToPx(float x, float y) { var a = Area; return new PointF(a.X + x * a.Width, a.Y + y * a.Height); }
        PointF ToNorm(Point p)
        {
            var a = Area;
            return new PointF(Math.Max(0, Math.Min(1, (p.X - a.X) / a.Width)), Math.Max(0, Math.Min(1, (p.Y - a.Y) / a.Height)));
        }
        Font TextFont() => new Font("Segoe UI", Math.Max(11f, Area.Height / 26f), FontStyle.Bold, GraphicsUnit.Pixel);

        bool Near(Marker m, Point p) { var c = ToPx(m.X, m.Y); return (c.X - p.X) * (c.X - p.X) + (c.Y - p.Y) * (c.Y - p.Y) <= R * R; }

        static float Dist(PointF p, PointF a, PointF b)
        {
            float dx = b.X - a.X, dy = b.Y - a.Y, len = dx * dx + dy * dy;
            float t = len < 1e-3f ? 0 : Math.Max(0, Math.Min(1, ((p.X - a.X) * dx + (p.Y - a.Y) * dy) / len));
            float x = a.X + t * dx - p.X, y = a.Y + t * dy - p.Y;
            return (float)Math.Sqrt(x * x + y * y);
        }

        bool HitShape(Shape s, Point p)
        {
            var a = ToPx(s.X1, s.Y1);
            if (s.Kind == ShapeKind.Text)
            {
                using (var g = CreateGraphics()) using (var f = TextFont())
                    return new RectangleF(a, g.MeasureString(s.Text, f)).Contains(p);
            }
            return Dist(p, a, ToPx(s.X2, s.Y2)) < 8;
        }

        // ---- mouse ----
        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            Focus();
            if (ReadOnly) return;
            if (e.Button == MouseButtons.Right)
            {
                var m = Markers.LastOrDefault(x => Near(x, e.Location));
                if (m != null) { Markers.Remove(m); NotifyChanged(); return; }
                var s = Shapes.LastOrDefault(x => HitShape(x, e.Location));
                if (s != null) { Shapes.Remove(s); NotifyChanged(); }
                return;
            }
            if (e.Button != MouseButtons.Left) return;
            var n = ToNorm(e.Location); _last = n;
            if (CurrentTool == Tool.Select)
            {
                _dragM = Markers.LastOrDefault(x => Near(x, e.Location));
                if (_dragM == null) _dragS = Shapes.LastOrDefault(x => HitShape(x, e.Location));
            }
            else if (CurrentTool == Tool.Text)
            {
                string t = Prompt.Ask("Add text");
                if (!string.IsNullOrWhiteSpace(t))
                { Shapes.Add(new Shape { Kind = ShapeKind.Text, X1 = n.X, Y1 = n.Y, Text = t, Argb = PenColor.ToArgb() }); NotifyChanged(); }
            }
            else
            {
                _temp = new Shape
                {
                    Kind = CurrentTool == Tool.Arrow ? ShapeKind.Arrow : ShapeKind.Line,
                    X1 = n.X, Y1 = n.Y, X2 = n.X, Y2 = n.Y, Argb = PenColor.ToArgb(), Dashed = Dashed
                };
            }
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            var n = ToNorm(e.Location);
            if (_dragM != null) { _dragM.X = n.X; _dragM.Y = n.Y; }
            else if (_dragS != null)
            {
                float dx = n.X - _last.X, dy = n.Y - _last.Y;
                _dragS.X1 += dx; _dragS.Y1 += dy; _dragS.X2 += dx; _dragS.Y2 += dy; _last = n;
            }
            else if (_temp != null) { _temp.X2 = n.X; _temp.Y2 = n.Y; }
            else return;
            Invalidate();
        }

        protected override void OnMouseUp(MouseEventArgs e)
        {
            base.OnMouseUp(e);
            bool changed = _dragM != null || _dragS != null;
            if (_temp != null)
            {
                if (Dist(ToPx(_temp.X2, _temp.Y2), ToPx(_temp.X1, _temp.Y1), ToPx(_temp.X1, _temp.Y1)) > 6)
                { Shapes.Add(_temp); changed = true; }
                _temp = null;
            }
            _dragM = null; _dragS = null;
            if (changed) NotifyChanged();
        }

        // ---- painting ----
        protected override void OnPaint(PaintEventArgs e)
        {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            var a = Area;
            if (_img != null) g.DrawImage(_img, a);
            else if (DrawPitch) DrawCourt(g, a, Court);
            else g.DrawString("No frame captured - you can still draw here", Font, Brushes.Gray, 10, 10);

            foreach (var s in Shapes) DrawShape(g, s);
            if (_temp != null) DrawShape(g, _temp);

            using (var f = new Font("Segoe UI", 8, FontStyle.Bold))
            using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
                foreach (var m in Markers)
                {
                    var p = ToPx(m.X, m.Y);
                    var rect = new RectangleF(p.X - R, p.Y - R, 2 * R, 2 * R);
                    using (var b = new SolidBrush(m.Own ? Color.RoyalBlue : Color.Crimson)) g.FillEllipse(b, rect);
                    g.DrawEllipse(Pens.White, rect);
                    g.DrawString(m.Label, f, Brushes.White, rect, sf);
                    if (!string.IsNullOrEmpty(m.Name)) g.DrawString(m.Name, f, Brushes.White, p.X, p.Y + R + 8, sf);
                }
        }

        void DrawShape(Graphics g, Shape s)
        {
            var c = Color.FromArgb(s.Argb);
            var p1 = ToPx(s.X1, s.Y1);
            if (s.Kind == ShapeKind.Text)
            {
                using (var f = TextFont()) using (var b = new SolidBrush(c))
                { g.DrawString(s.Text, f, Brushes.Black, p1.X + 1.5f, p1.Y + 1.5f); g.DrawString(s.Text, f, b, p1); }
                return;
            }
            AdjustableArrowCap cap = s.Kind == ShapeKind.Arrow ? new AdjustableArrowCap(5, 5) : null;
            using (var pen = new Pen(c, 3))
            {
                if (s.Dashed) pen.DashStyle = DashStyle.Dash;
                if (cap != null) pen.CustomEndCap = cap;
                g.DrawLine(pen, p1, ToPx(s.X2, s.Y2));
            }
            if (cap != null) cap.Dispose();
        }

        static void DrawCourt(Graphics g, RectangleF a, SportType t)
        {
            if (t == SportType.Basketball) DrawBasketball(g, a);
            else if (t == SportType.Volleyball) DrawVolleyball(g, a);
            else DrawField(g, a);
        }

        static void DrawField(Graphics g, RectangleF a)
        {
            using (var b1 = new SolidBrush(Color.FromArgb(34, 120, 52)))
            using (var b2 = new SolidBrush(Color.FromArgb(40, 134, 60)))
                for (int i = 0; i < 10; i++)
                    g.FillRectangle(i % 2 == 0 ? b1 : b2, a.X + a.Width * i / 10, a.Y, a.Width / 10 + 1, a.Height);
            using (var pen = new Pen(Color.FromArgb(230, 255, 255, 255), 2))
            {
                float m = 10, x = a.X + m, y = a.Y + m, w = a.Width - 2 * m, h = a.Height - 2 * m;
                g.DrawRectangle(pen, x, y, w, h);
                g.DrawLine(pen, x + w / 2, y, x + w / 2, y + h);
                float c = h / 5;
                g.DrawEllipse(pen, x + w / 2 - c, y + h / 2 - c, 2 * c, 2 * c);
                float bw = w / 6, bh = h / 2;
                g.DrawRectangle(pen, x, y + (h - bh) / 2, bw, bh);
                g.DrawRectangle(pen, x + w - bw, y + (h - bh) / 2, bw, bh);
            }
        }

        static void DrawBasketball(Graphics g, RectangleF a)
        {
            using (var b = new SolidBrush(Color.FromArgb(176, 122, 64))) g.FillRectangle(b, a);
            using (var pen = new Pen(Color.FromArgb(235, 255, 255, 255), 2))
            {
                float m = 10, x = a.X + m, y = a.Y + m, w = a.Width - 2 * m, h = a.Height - 2 * m, cy = y + h / 2;
                g.DrawRectangle(pen, x, y, w, h);
                g.DrawLine(pen, x + w / 2, y, x + w / 2, y + h);
                g.DrawEllipse(pen, x + w / 2 - h * 0.12f, cy - h * 0.12f, h * 0.24f, h * 0.24f);
                foreach (int dir in new[] { 1, -1 })
                {
                    float bx = dir == 1 ? x : x + w, keyW = w * 0.2f, keyH = h * 0.33f;
                    g.DrawRectangle(pen, dir == 1 ? bx : bx - keyW, cy - keyH / 2, keyW, keyH);
                    g.DrawEllipse(pen, bx + dir * keyW - keyH / 2, cy - keyH / 2, keyH, keyH);
                    float hx = bx + dir * w * 0.055f;
                    g.DrawEllipse(pen, hx - 6, cy - 6, 12, 12);
                    float rx = w * 0.24f, ry = h * 0.45f, ang = 68 * (float)Math.PI / 180;
                    float ex = hx + dir * rx * (float)Math.Cos(ang), ey = ry * (float)Math.Sin(ang);
                    g.DrawArc(pen, hx - rx, cy - ry, 2 * rx, 2 * ry, dir == 1 ? -68 : 112, 136);
                    g.DrawLine(pen, bx, cy - ey, ex, cy - ey);
                    g.DrawLine(pen, bx, cy + ey, ex, cy + ey);
                }
            }
        }

        static void DrawVolleyball(Graphics g, RectangleF a)
        {
            using (var b = new SolidBrush(Color.FromArgb(24, 52, 92))) g.FillRectangle(b, a);
            float mx = a.Width * 0.06f, my = a.Height * 0.12f;
            var c = new RectangleF(a.X + mx, a.Y + my, a.Width - 2 * mx, a.Height - 2 * my);
            float cx = c.X + c.Width / 2;
            using (var b = new SolidBrush(Color.FromArgb(214, 134, 62))) g.FillRectangle(b, c);
            using (var pen = new Pen(Color.White, 2))
            {
                g.DrawRectangle(pen, c.X, c.Y, c.Width, c.Height);
                g.DrawLine(pen, cx - c.Width / 6, c.Y, cx - c.Width / 6, c.Bottom);
                g.DrawLine(pen, cx + c.Width / 6, c.Y, cx + c.Width / 6, c.Bottom);
            }
            using (var net = new Pen(Color.White, 5)) g.DrawLine(net, cx, c.Y - 12, cx, c.Bottom + 12);
        }
    }

    static class Prompt
    {
        public static string Ask(string title, bool secret = false)
        {
            using (var f = new Form
            {
                Text = title, Width = 360, Height = 130, FormBorderStyle = FormBorderStyle.FixedDialog,
                StartPosition = FormStartPosition.CenterParent, MaximizeBox = false, MinimizeBox = false
            })
            {
                var tb = new TextBox { Left = 12, Top = 12, Width = 320, UseSystemPasswordChar = secret };
                var ok = new Button { Text = "OK", Left = 256, Top = 44, DialogResult = DialogResult.OK };
                f.Controls.Add(tb); f.Controls.Add(ok); f.AcceptButton = ok;
                return f.ShowDialog() == DialogResult.OK ? tb.Text : null;
            }
        }
    }
}
