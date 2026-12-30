import { useEffect, useRef, useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { askConfirm } from '../lib/ask';
import { locale } from '../lib/i18n';
import { useLongPress } from '../lib/longpress';
import ActionSheet from './ActionSheet';
import { initViewport } from '../lib/viewport';
import type { ChatChannel, ChatMessage } from '../lib/types';

const POLL_MS = 2500;
const hm = (ts: number) => new Date(ts).toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
const dayKey = (ts: number) => new Date(ts).toDateString();
function dayLabel(ts: number) {
  const d = new Date(ts), now = new Date(), y = new Date(); y.setDate(now.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return t('Today');
  if (d.toDateString() === y.toDateString()) return t('Yesterday');
  return d.toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' });
}

/** Team chat with channels (Team / Coaches / Parents) in speech bubbles. `active` = the Chat tab is open, so messages count as read. */
export default function Chat({ active, onUnread, canModerate }: { canModerate?: boolean; active: boolean; onUnread: (n: number) => void }) {
  const [channels, setChannels] = useState<ChatChannel[]>([]);
  const [key, setKey] = useState('team');
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [text, setText] = useState('');
  const [menu, setMenu] = useState<ChatMessage | null>(null);
  const [reply, setReply] = useState<ChatMessage | null>(null);
  const [editing, setEditing] = useState<ChatMessage | null>(null);
  const [note, setNote] = useState('');
  const last = useRef(0), keyRef = useRef('team'), activeRef = useRef(active);
  const box = useRef<HTMLDivElement>(null), input = useRef<HTMLTextAreaElement>(null);
  const lp = useLongPress();
  keyRef.current = key; activeRef.current = active;
  const composer = useRef<HTMLDivElement>(null);
  useEffect(() => {                                   // the message list takes exactly the space that is left, so the text field never leaves the screen (also above the phone keyboard)
    initViewport();
    const fit = () => {
      const b = box.current, c = composer.current;
      if (!b || !c || !b.offsetParent) return;
      const vh = window.visualViewport?.height ?? window.innerHeight;
      const top = b.getBoundingClientRect().top + (window.visualViewport?.offsetTop ?? 0);
      b.style.height = `${Math.max(110, vh - top - c.offsetHeight - 24)}px`;
    };
    fit();
    const timer = setInterval(fit, 700);              // cheap: catches layout changes (reply bar, channel tabs, orientation)
    window.addEventListener('teamora:viewport', fit); window.addEventListener('resize', fit);
    return () => { clearInterval(timer); window.removeEventListener('teamora:viewport', fit); window.removeEventListener('resize', fit); };
  }, [active, key]);

  async function poll() {
    const k = keyRef.current;
    try {
      const cs = await api.get<{ channels: ChatChannel[] }>('/api/chat/channels');
      setChannels(cs.channels);
      onUnread(cs.channels.reduce((s, c) => s + (c.key === k && activeRef.current ? 0 : c.unread), 0));
      if (!cs.channels.some(c => c.key === k) && cs.channels[0]) { setKey(cs.channels[0].key); return; }
      const r = await api.get<{ messages: ChatMessage[]; ids: number[]; edits: { id: number; text: string; edited: number }[] }>(
        `/api/chat?channel=${k}&after=${last.current}${activeRef.current ? '&read=1' : ''}`);
      if (k !== keyRef.current) return;
      const fresh = r.messages.filter(m => m.id > last.current);
      if (fresh.length) last.current = fresh[fresh.length - 1].id;
      const alive = new Set(r.ids), lo = r.ids.length ? Math.min(...r.ids) : 0;        // messages removed for everybody (or just for me) disappear
      const ed = new Map(r.edits.map(e => [e.id, e]));
      setMsgs(m => {
        const kept = m.filter(x => alive.has(x.id) || (r.ids.length > 0 && x.id < lo));
        let changed = kept.length !== m.length || fresh.length > 0;
        const next = kept.map(x => { const e = ed.get(x.id); if (e && (e.edited !== x.edited || e.text !== x.text)) { changed = true; return { ...x, text: e.text, edited: e.edited }; } return x; });
        return changed ? [...next, ...fresh] : m;
      });
    } catch { /* next poll tries again */ }
  }
  useEffect(() => { last.current = 0; setMsgs([]); setReply(null); setEditing(null); poll(); }, [key, active]);
  useEffect(() => {
    const i = setInterval(() => { if (!document.hidden) poll(); }, POLL_MS);
    return () => clearInterval(i);
  }, []);
  const stick = useRef(true);
  useEffect(() => { const b = box.current; if (b && stick.current) b.scrollTop = b.scrollHeight; }, [msgs.length, reply, editing]);
  useEffect(() => { if (note) { const i = setTimeout(() => setNote(''), 2200); return () => clearTimeout(i); } }, [note]);

  async function send() {
    const s = text.trim();
    if (!s) return;
    try {
      if (editing) {
        const r = await api.patch<{ message: ChatMessage }>(`/api/chat/${editing.id}`, { text: s });
        setMsgs(m => m.map(x => (x.id === editing.id ? { ...x, text: r.message.text, edited: r.message.edited } : x)));
        setEditing(null);
      } else { stick.current = true; await api.post('/api/chat', { channel: key, text: s, replyTo: reply?.id }); setReply(null); }
      setText(''); poll();
    } catch (e) { alert(errMsg(e)); }
  }
  async function removeAll(m: ChatMessage) {
    if (!(await askConfirm(t('Delete this message for everybody?'), { danger: true }))) return;
    try { await api.del(`/api/chat/${m.id}`); setMsgs(x => x.filter(y => y.id !== m.id)); }
    catch (e) { alert(errMsg(e)); }
  }
  async function removeMe(m: ChatMessage) {
    try { await api.post(`/api/chat/${m.id}/hide`); setMsgs(x => x.filter(y => y.id !== m.id)); }
    catch (e) { alert(errMsg(e)); }
  }
  async function share(m: ChatMessage) {
    const body = `${m.sender}: ${m.text}`;
    try {
      if (navigator.share) await navigator.share({ text: body });
      else { await navigator.clipboard.writeText(body); setNote(t('Copied to the clipboard')); }
    } catch { /* the person closed the share sheet */ }
  }
  async function copy(m: ChatMessage) { try { await navigator.clipboard.writeText(m.text); setNote(t('Copied to the clipboard')); } catch { /* not allowed */ } }
  function startReply(m: ChatMessage) { setEditing(null); setReply(m); input.current?.focus(); }
  function startEdit(m: ChatMessage) { setReply(null); setEditing(m); setText(m.text); input.current?.focus(); }
  function cancelCompose() { if (editing) setText(''); setEditing(null); setReply(null); }
  function jump(id: number) { const el = box.current?.querySelector(`[data-mid="${id}"]`); if (el) { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); el.classList.add('flash'); setTimeout(() => el.classList.remove('flash'), 1200); } }
  const staff = (r: string) => r === 'Coach' || r === 'Assistant';

  return (
    <div className="chat">
      <div className="tabs chat-tabs">
        {channels.map(c => (
          <button key={c.key} className={key === c.key ? 'on' : ''} onClick={() => setKey(c.key)}>
            {t(c.name)}{c.unread > 0 && key !== c.key && <span className="badge">{c.unread}</span>}
          </button>
        ))}
      </div>
      <div className="chatbox" ref={box} onScroll={e => { const b = e.currentTarget; stick.current = b.scrollHeight - b.scrollTop - b.clientHeight < 80; }}>
        {msgs.length === 0 && <small>{t('No messages yet - say hello to your team.')}</small>}
        {msgs.map((m, i) => {
          const prev = msgs[i - 1], newDay = !prev || dayKey(prev.ts) !== dayKey(m.ts);
          const first = newDay || prev.sender !== m.sender || prev.mine !== m.mine || m.ts - prev.ts > 5 * 60_000;
          return (
            <div key={m.id}>
              {newDay && <div className="daysep"><span>{dayLabel(m.ts)}</span></div>}
              <div className={'bubble-row ' + (m.mine ? 'mine' : 'theirs') + (first ? ' first' : '')} data-mid={m.id}>
                <div {...lp(() => setMenu(m))} className="bubble pressable">
                  {!m.mine && first && <b className={'who ' + (staff(m.role) ? 'coach' : 'player')}>{m.sender}{m.role !== 'Player' && m.role !== 'Parent' ? `  (${t(m.role).toLowerCase()})` : ''}</b>}
                  {m.replyTo && (
                    <div className="quote" onClick={() => m.replyTo!.id && jump(m.replyTo!.id)}>
                      {m.replyTo.id ? <><b>{m.replyTo.sender}</b><span>{m.replyTo.text}</span></> : <i>{t('Original message was removed')}</i>}
                    </div>
                  )}
                  <span className="btext">{m.text}</span>
                  <span className="meta">{m.edited > 0 && <i>{t('edited')}</i>}{hm(m.ts)}</span>
                  <button className="dots" aria-label={t('Message options')} title={t('Message options')} onClick={() => setMenu(m)}>⋯</button>
                </div>
              </div>
            </div>
          );
        })}
      </div>
      {note && <div className="chatnote">{note}</div>}
      {(reply || editing) && (
        <div className="composebar">
          <div><b>{editing ? t('Edit message') : t('Replying to {0}', reply!.sender)}</b><span>{(editing ?? reply)!.text}</span></div>
          <button className="card" aria-label={t('Cancel')} onClick={cancelCompose}>✕</button>
        </div>
      )}
      <div className="composer" ref={composer}>
        <textarea ref={input} rows={1} aria-label={t('Message')} placeholder={t('Write a message…')} maxLength={2000} value={text}
          onChange={e => setText(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } if (e.key === 'Escape') cancelCompose(); }} />
        <button onClick={send}>{editing ? t('Save') : t('Send')}</button>
      </div>
      {menu && (
        <ActionSheet title={menu.sender} onClose={() => setMenu(null)}
          top={<div className="msgprev">{menu.text.length > 160 ? menu.text.slice(0, 160) + '…' : menu.text}</div>}
          actions={[
            { icon: '↩', label: t('Reply'), onClick: () => startReply(menu) },
            { icon: '✎', label: t('Edit'), hidden: !menu.mine, onClick: () => startEdit(menu) },
            { icon: '⧉', label: t('Copy text'), onClick: () => copy(menu) },
            { icon: '↗', label: t('Share'), onClick: () => share(menu) },
            { icon: '🗑', label: t('Remove for me'), onClick: () => removeMe(menu) },
            { icon: '🗑', label: t('Remove for everybody'), danger: true, hidden: !menu.mine && !canModerate, onClick: () => removeAll(menu) },
          ]} />
      )}
    </div>
  );
}
