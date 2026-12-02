import { useEffect, useRef, useState } from 'react';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { when } from '../lib/util';
import type { ChatChannel, ChatMessage } from '../lib/types';

const POLL_MS = 2500;

/** Team chat with channels (Team / Coaches / Parents). `active` = the Chat tab is open, so messages count as read. */
export default function Chat({ active, onUnread }: { active: boolean; onUnread: (n: number) => void }) {
  const [channels, setChannels] = useState<ChatChannel[]>([]);
  const [key, setKey] = useState('team');
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [text, setText] = useState('');
  const last = useRef(0), keyRef = useRef('team'), activeRef = useRef(active);
  const box = useRef<HTMLDivElement>(null);
  keyRef.current = key; activeRef.current = active;

  async function poll() {
    const k = keyRef.current;
    try {
      const cs = await api.get<{ channels: ChatChannel[] }>('/api/chat/channels');
      setChannels(cs.channels);
      onUnread(cs.channels.reduce((s, c) => s + (c.key === k && activeRef.current ? 0 : c.unread), 0));
      if (!cs.channels.some(c => c.key === k) && cs.channels[0]) { setKey(cs.channels[0].key); return; }
      const r = await api.get<{ messages: ChatMessage[] }>(`/api/chat?channel=${k}&after=${last.current}${activeRef.current ? '&read=1' : ''}`);
      if (k !== keyRef.current) return;
      const fresh = r.messages.filter(m => m.id > last.current);
      if (!fresh.length) return;
      last.current = fresh[fresh.length - 1].id;
      setMsgs(m => [...m, ...fresh]);
    } catch { /* next poll tries again */ }
  }
  useEffect(() => { last.current = 0; setMsgs([]); poll(); }, [key, active]);
  useEffect(() => {
    const i = setInterval(() => { if (!document.hidden) poll(); }, POLL_MS);
    return () => clearInterval(i);
  }, []);
  useEffect(() => { const b = box.current; if (b) b.scrollTop = b.scrollHeight; }, [msgs.length]);

  async function send() {
    const s = text.trim();
    if (!s) return;
    try { await api.post('/api/chat', { channel: key, text: s }); setText(''); poll(); }
    catch (e) { alert(errMsg(e)); }
  }
  const staff = (r: string) => r === 'Coach' || r === 'Assistant';

  return (
    <div>
      <div className="tabs chat-tabs">
        {channels.map(c => (
          <button key={c.key} className={key === c.key ? 'on' : ''} onClick={() => setKey(c.key)}>
            {t(c.name)}{c.unread > 0 && key !== c.key && <span className="badge">{c.unread}</span>}
          </button>
        ))}
      </div>
      <div className="chatbox" ref={box}>
        {msgs.length === 0 && <small>{t('No messages yet - say hello to your team.')}</small>}
        {msgs.map(m => (
          <div className="msg" key={m.id}>
            <b className={staff(m.role) ? 'coach' : 'player'}>{m.sender}{m.role !== 'Player' && m.role !== 'Parent' ? `  (${t(m.role).toLowerCase()})` : ''}</b>
            <small>{when(m.ts)}</small>
            <div>{m.text}</div>
          </div>
        ))}
      </div>
      <div className="row" style={{ marginTop: 12, flexWrap: 'nowrap' }}>
        <input aria-label={t('Message')} placeholder={t('Write a message…')} maxLength={2000} value={text}
          onChange={e => setText(e.target.value)} onKeyDown={e => e.key === 'Enter' && send()} />
        <button style={{ width: 100 }} onClick={send}>{t('Send')}</button>
      </div>
    </div>
  );
}
