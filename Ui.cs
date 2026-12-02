using System;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;

namespace Teamora
{
    // Shared look & feel: one opaque dark theme (no transparent controls = much faster painting)
    public static class Ui
    {
        public static readonly Color
            Bg = Color.FromArgb(11, 18, 32), Side = Color.FromArgb(8, 13, 24), Surface = Color.FromArgb(17, 26, 46),
            Card = Color.FromArgb(27, 40, 68), Border = Color.FromArgb(40, 55, 88), Accent = Color.FromArgb(59, 130, 246),
            Danger = Color.FromArgb(200, 64, 72), Good = Color.FromArgb(46, 160, 105),
            Fg = Color.FromArgb(232, 238, 250), Muted = Color.FromArgb(139, 154, 184);

        public static Font F(float size = 9.5f, FontStyle style = FontStyle.Regular) => new Font("Segoe UI", size, style);

        static Color Lighten(Color c) => Color.FromArgb(Math.Min(255, c.R + 24), Math.Min(255, c.G + 24), Math.Min(255, c.B + 24));

        public static T Dark<T>(T c) where T : Control { c.BackColor = Card; c.ForeColor = Fg; return c; }

        public static Button Btn(string text, EventHandler click, Color? color = null)
        {
            var c = color ?? Accent;
            var b = new Button
            {
                Text = text, AutoSize = true, FlatStyle = FlatStyle.Flat, BackColor = c, ForeColor = Fg, Font = F(),
                Cursor = Cursors.Hand, Padding = new Padding(10, 4, 10, 4), Margin = new Padding(3), UseVisualStyleBackColor = false
            };
            b.FlatAppearance.BorderSize = 0;
            b.FlatAppearance.MouseOverBackColor = Lighten(c);
            if (click != null) b.Click += click;
            return b;
        }

        public static Button FormBtn(string text, EventHandler click, Color? color = null)
        {
            var b = Btn(text, click, color); b.AutoSize = false; b.Size = new Size(266, 36); return b;
        }

        public static Label Cap(string t) => new Label { Text = t, AutoSize = true, ForeColor = Muted, BackColor = Color.Transparent, Margin = new Padding(3, 10, 3, 2) };

        public static Label Title(string t) => new Label
        {
            Text = t, Dock = DockStyle.Top, Height = 56, Font = F(20, FontStyle.Bold), ForeColor = Fg,
            BackColor = Color.Transparent, TextAlign = ContentAlignment.MiddleLeft
        };

        public static FlowLayoutPanel Bar() =>
            new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, Padding = new Padding(0, 2, 0, 8), BackColor = Color.Transparent };

        public static ListBox DarkList() => new StyledList { Dock = DockStyle.Fill };

        public static void StyleGrid(DataGridView g)
        {
            g.BorderStyle = BorderStyle.None; g.BackgroundColor = Surface; g.GridColor = Border;
            g.EnableHeadersVisualStyles = false;
            g.CellBorderStyle = DataGridViewCellBorderStyle.SingleHorizontal;
            g.ColumnHeadersBorderStyle = DataGridViewHeaderBorderStyle.None;
            g.ColumnHeadersHeightSizeMode = DataGridViewColumnHeadersHeightSizeMode.DisableResizing;
            g.ColumnHeadersHeight = 40;
            var h = g.ColumnHeadersDefaultCellStyle;
            h.BackColor = Card; h.ForeColor = Fg; h.SelectionBackColor = Card; h.SelectionForeColor = Fg; h.Font = F(9.5f, FontStyle.Bold);
            var d = g.DefaultCellStyle;
            d.BackColor = Surface; d.ForeColor = Fg; d.SelectionBackColor = Color.FromArgb(37, 70, 140); d.SelectionForeColor = Fg; d.Font = F(10f);
            g.RowHeadersVisible = false; g.AllowUserToAddRows = false; g.AllowUserToDeleteRows = false; g.AllowUserToResizeRows = false;
            g.ReadOnly = true; g.MultiSelect = false; g.SelectionMode = DataGridViewSelectionMode.FullRowSelect;
            g.RowTemplate.Height = 36; g.AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill;
            typeof(DataGridView).GetProperty("DoubleBuffered", BindingFlags.Instance | BindingFlags.NonPublic).SetValue(g, true, null);
        }
    }

    public class ListItem { public object Tag; public string Text; public override string ToString() => Text; }

    public class StyledList : ListBox
    {
        public StyledList()
        {
            DrawMode = DrawMode.OwnerDrawFixed; ItemHeight = 36; BorderStyle = BorderStyle.None; IntegralHeight = false;
            BackColor = Ui.Surface; ForeColor = Ui.Fg; Font = Ui.F(10f); DoubleBuffered = true;
        }

        protected override void OnDrawItem(DrawItemEventArgs e)
        {
            if (e.Index < 0) return;
            bool sel = (e.State & DrawItemState.Selected) != 0;
            using (var b = new SolidBrush(sel ? Color.FromArgb(37, 70, 140) : (e.Index % 2 == 0 ? Ui.Surface : Color.FromArgb(21, 32, 56))))
                e.Graphics.FillRectangle(b, e.Bounds);
            var r = new Rectangle(e.Bounds.X + 12, e.Bounds.Y, e.Bounds.Width - 16, e.Bounds.Height);
            TextRenderer.DrawText(e.Graphics, Convert.ToString(Items[e.Index]), Font, r, Ui.Fg,
                TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
        }
    }

    public class CardPanel : Panel
    {
        public CardPanel() { BackColor = Ui.Surface; Padding = new Padding(14); DoubleBuffered = true; }
        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            using (var p = new Pen(Ui.Border)) e.Graphics.DrawRectangle(p, 0, 0, Width - 1, Height - 1);
        }
    }
}
