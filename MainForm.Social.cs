using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using static Teamora.Ui;

namespace Teamora
{
    // Schedule (matches & trainings with RSVP) and team chat
    public partial class MainForm
    {
        // ----- schedule -----
        ListBox lstEvents = DarkList();
        Label lblEvDetail = new Label { Dock = DockStyle.Fill, ForeColor = Fg, BackColor = Color.Transparent, Font = F(10f) };
        TextBox txtEvTitle = Dark(new TextBox { BorderStyle = BorderStyle.FixedSingle, Width = 266 });
        TextBox txtEvPlace = Dark(new TextBox { BorderStyle = BorderStyle.FixedSingle, Width = 266 });
        TextBox txtEvNotes = Dark(new TextBox { BorderStyle = BorderStyle.FixedSingle, Width = 266, Multiline = true, Height = 70 });
        ComboBox cmbKind = Dark(new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, FlatStyle = FlatStyle.Flat, Width = 266 });
        DateTimePicker dtp = new DateTimePicker { Format = DateTimePickerFormat.Custom, CustomFormat = "ddd d MMM yyyy    HH:mm", Width = 266 };
        List<Rsvp> _rsvps = new List<Rsvp>();

        TeamEvent SelectedEvent() { var it = lstEvents.SelectedItem as ListItem; return it == null ? null : it.Tag as TeamEvent; }

        string EventText(TeamEvent e)
        {
            int go = _rsvps.Count(r => r.EventId == e.Id && r.Going), no = _rsvps.Count(r => r.EventId == e.Id && !r.Going);
            var mine = _rsvps.FirstOrDefault(r => r.EventId == e.Id && r.User == _user.Username);
            string t = $"{e.Start:ddd d MMM  HH:mm}     {(e.Kind ?? "").ToUpper()}     {e.Title}";
            if (!string.IsNullOrEmpty(e.Location)) t += "     @ " + e.Location;
            t += $"          \u2713 {go}    \u2717 {no}";
            if (mine != null) t += mine.Going ? "     (you: going)" : "     (you: can't make it)";
            return t;
        }

        void RefreshSchedule()
        {
            _rsvps = Json.LoadList<Rsvp>(_data.RsvpFile) ?? _rsvps;
            var sel = SelectedEvent();
            var items = _data.Events.OrderBy(e => e.Ticks).Select(e => new ListItem { Tag = e, Text = EventText(e) }).ToList();
            lstEvents.DataSource = null;
            lstEvents.DataSource = items;
            int idx = items.FindIndex(i => sel != null && ((TeamEvent)i.Tag).Id == sel.Id);
            lstEvents.SelectedIndex = idx >= 0 ? idx : (items.Count > 0 ? 0 : -1);
            ShowEventDetail();
        }

        void ShowEventDetail()
        {
            var ev = SelectedEvent();
            if (ev == null) { lblEvDetail.Text = "No event selected."; return; }
            string going = string.Join(", ", _rsvps.Where(r => r.EventId == ev.Id && r.Going).Select(r => r.Display));
            string no = string.Join(", ", _rsvps.Where(r => r.EventId == ev.Id && !r.Going).Select(r => r.Display));
            lblEvDetail.Text = $"{ev.Title}  \u00B7  {ev.Kind}\n{ev.Start:dddd d MMMM yyyy, HH:mm}" +
                               (string.IsNullOrEmpty(ev.Location) ? "" : "   @ " + ev.Location) +
                               (string.IsNullOrEmpty(ev.Notes) ? "" : "\n\n" + ev.Notes) +
                               $"\n\nGoing: {(going == "" ? "-" : going)}\nCan't make it: {(no == "" ? "-" : no)}";
        }

        void SetRsvp(bool going)
        {
            var ev = SelectedEvent();
            if (ev == null) { MessageBox.Show("Select an event first."); return; }
            var list = Json.LoadList<Rsvp>(_data.RsvpFile);
            if (list == null) { MessageBox.Show("The schedule is busy, try again in a moment."); return; }
            list.RemoveAll(r => r.EventId == ev.Id && r.User == _user.Username);
            list.Add(new Rsvp { EventId = ev.Id, User = _user.Username, Display = _user.DisplayName, Going = going });
            Json.Save(_data.RsvpFile, list);
            RefreshSchedule();
        }

        Panel BuildSchedulePage()
        {
            var page = new Panel();
            cmbKind.Items.AddRange(new object[] { "Match", "Training" }); cmbKind.SelectedIndex = 0;
            lstEvents.SelectedIndexChanged += (s, e) => ShowEventDetail();

            var right = new Panel { Dock = DockStyle.Fill, BackColor = Bg, Padding = new Padding(IsCoach ? 16 : 0, 0, 0, 0) };
            var detail = new CardPanel { Dock = DockStyle.Bottom, Height = 190 };
            detail.Controls.Add(lblEvDetail);
            if (!IsCoach)
            {
                var rs = Bar(); rs.Dock = DockStyle.Bottom;
                rs.Controls.AddRange(new Control[] { Btn("I'm going", (s, e) => SetRsvp(true), Good), Btn("Can't make it", (s, e) => SetRsvp(false), Danger) });
                detail.Controls.Add(rs);
            }
            right.Controls.Add(lstEvents);
            right.Controls.Add(new Panel { Dock = DockStyle.Bottom, Height = 12, BackColor = Bg });
            right.Controls.Add(detail);
            page.Controls.Add(right);

            if (IsCoach)
            {
                var flow = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, BackColor = Surface };
                flow.Controls.AddRange(new Control[] {
                    Cap("Title (e.g. vs Slavia, Tuesday practice)"), txtEvTitle, Cap("Type"), cmbKind, Cap("Date & time"), dtp,
                    Cap("Location"), txtEvPlace, Cap("Notes"), txtEvNotes,
                    FormBtn("Add event", (s, e) =>
                    {
                        if (string.IsNullOrWhiteSpace(txtEvTitle.Text)) { MessageBox.Show("Give the event a title."); return; }
                        _data.Events.Add(new TeamEvent { Id = Guid.NewGuid().ToString("N"), Title = txtEvTitle.Text.Trim(), Kind = (string)cmbKind.SelectedItem, Ticks = dtp.Value.Ticks, Location = txtEvPlace.Text.Trim(), Notes = txtEvNotes.Text.Trim() });
                        txtEvTitle.Clear(); txtEvPlace.Clear(); txtEvNotes.Clear();
                        Save(); RefreshSchedule();
                    }),
                    FormBtn("Delete selected event", (s, e) =>
                    {
                        var ev = SelectedEvent();
                        if (ev != null && MessageBox.Show("Delete \"" + ev.Title + "\"?", "Delete event", MessageBoxButtons.YesNo) == DialogResult.Yes)
                        { _data.Events.Remove(ev); Save(); RefreshSchedule(); }
                    }, Danger)
                });
                var form = new CardPanel { Dock = DockStyle.Left, Width = 300 };
                form.Controls.Add(flow);
                page.Controls.Add(form);
            }
            page.Controls.Add(Title("Schedule"));
            return page;
        }

        // ----- team chat -----
        RichTextBox rtb = new RichTextBox { Dock = DockStyle.Fill, ReadOnly = true, BorderStyle = BorderStyle.None, BackColor = Surface, ForeColor = Fg, Font = F(10.5f), Padding = new Padding(8) };
        TextBox txtChat = Dark(new TextBox { Dock = DockStyle.Fill, BorderStyle = BorderStyle.FixedSingle, Font = F(11f) });
        int _chatShown;
        DateTime _chatStamp;

        void AppendMsg(ChatMessage m)
        {
            bool coach = m.Role == "Coach";
            rtb.SelectionStart = rtb.TextLength; rtb.SelectionLength = 0;
            rtb.SelectionFont = F(10.5f, FontStyle.Bold); rtb.SelectionColor = coach ? Color.Gold : Color.FromArgb(120, 170, 255);
            rtb.AppendText(m.Sender + (coach ? "  (coach)" : ""));
            rtb.SelectionFont = F(8.5f); rtb.SelectionColor = Muted;
            rtb.AppendText("   " + new DateTime(m.Ticks).ToString("d MMM HH:mm") + "\n");
            rtb.SelectionFont = F(10.5f); rtb.SelectionColor = Fg;
            rtb.AppendText(m.Text + "\n\n");
            rtb.SelectionStart = rtb.TextLength; rtb.ScrollToCaret();
        }

        void PollChat()
        {
            string f = _data.ChatFile;
            if (!File.Exists(f)) return;
            var st = File.GetLastWriteTimeUtc(f);
            if (st == _chatStamp) return;
            var list = Json.LoadList<ChatMessage>(f);
            if (list == null) return;
            _chatStamp = st;
            for (int i = _chatShown; i < list.Count; i++) AppendMsg(list[i]);
            _chatShown = list.Count;
        }

        void SendChat()
        {
            string t = txtChat.Text.Trim();
            if (t == "") return;
            if (!Chat.Append(_data.ChatFile, new ChatMessage { Sender = _user.DisplayName, Role = _user.Role, Ticks = DateTime.Now.Ticks, Text = t }))
            { MessageBox.Show("Chat is busy, please send again."); return; }
            txtChat.Clear(); _chatStamp = DateTime.MinValue; PollChat();
        }

        Panel BuildChatPage()
        {
            var page = new Panel();
            var input = new Panel { Dock = DockStyle.Bottom, Height = 52, BackColor = Bg, Padding = new Padding(0, 12, 0, 0) };
            var send = Btn("Send", (s, e) => SendChat());
            send.AutoSize = false; send.Dock = DockStyle.Right; send.Width = 100;
            txtChat.KeyDown += (s, e) => { if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; SendChat(); } };
            input.Controls.Add(txtChat);
            input.Controls.Add(send);
            var box = new CardPanel { Dock = DockStyle.Fill, Padding = new Padding(4) };
            box.Controls.Add(rtb);
            page.Controls.Add(box);
            page.Controls.Add(input);
            page.Controls.Add(Title("Team chat"));
            return page;
        }
    }
}
