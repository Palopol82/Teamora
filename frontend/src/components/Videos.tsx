import { useEffect, useRef, useState } from 'react';
import AnnotationCanvas from './AnnotationCanvas';
import AnnotationBar, { defaultBar, type BarState } from './AnnotationBar';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { mmss } from '../lib/util';
import type { Keyframe, Shape, Tag, TabProps, VideoItem } from '../lib/types';

const fmt = (s: number) => `${mmss(s)}.${Math.floor((s % 1) * 10)}`;
const NO_SHAPES: Shape[] = [];

export default function Videos({ state, update, isCoach }: TabProps) {
  const { sport, players } = state;
  const vref = useRef<HTMLVideoElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const redo = useRef<Shape[]>([]);
  const [curId, setCurId] = useState('');
  const [keyId, setKeyId] = useState<string | null>(null);
  const [frame, setFrame] = useState<HTMLImageElement | null>(null);
  const [note, setNote] = useState('');
  const [bar, setBar] = useState<BarState>(defaultBar);
  const [tagPlayer, setTagPlayer] = useState('');
  const [filterType, setFilterType] = useState('');

  const cur = state.videos.find(v => v.id === curId) ?? null;
  const keys = cur ? [...cur.keyframes].sort((a, b) => a.time - b.time) : [];
  const key = keys.find(k => k.id === keyId) ?? null;
  const tags = cur ? [...cur.tags].sort((a, b) => a.time - b.time).filter(x => !filterType || x.type === filterType) : [];
  const evLabel = (code: string) => t(sport.events.find(e => e.code === code)?.label ?? code);
  const who = (id: string | null) => { const p = players.find(x => x.id === id); return p ? `#${p.number} ${p.name}` : ''; };

  const patchVideo = (id: string, fn: (v: VideoItem) => VideoItem) =>
    update(s => ({ ...s, videos: s.videos.map(v => (v.id === id ? fn(v) : v)) }));

  useEffect(() => {                       // the still image of the selected keyframe (served by Flask, same origin)
    setFrame(null); redo.current = [];
    if (!key?.hasFrame) return;
    const img = new Image();
    img.onload = () => setFrame(img);
    img.src = `/media/frame/${key.id}`;
  }, [key?.id, key?.hasFrame]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    const fd = new FormData();
    Array.from(files).forEach(f => fd.append('files', f));
    try {
      const { videos } = await api.post<{ videos: VideoItem[] }>('/api/videos', fd);
      update(s => ({ ...s, videos: [...s.videos, ...videos] }));
      setCurId(videos[videos.length - 1].id); setKeyId(null);
    } catch (e) { alert(errMsg(e)); }
    if (fileInput.current) fileInput.current.value = '';
  }

  async function removeVideo() {
    if (!cur || !confirm(t('Remove "{0}" and its keyframes?', cur.title))) return;
    try {
      await api.del(`/api/videos/${cur.id}`);
      update(s => ({ ...s, videos: s.videos.filter(v => v.id !== cur.id) }));
      setCurId(''); setKeyId(null);
    } catch (e) { alert(errMsg(e)); }
  }

  async function addKeyframe() {
    const v = vref.current;
    if (!cur || !v) return alert(t('Upload or select a video first.'));
    if (!v.videoWidth) return alert(t('The video is not ready yet (or this browser cannot play the format).'));
    v.pause();
    const c = document.createElement('canvas');          // grab the current frame straight from the <video>
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext('2d')!.drawImage(v, 0, 0);
    const blob = await new Promise<Blob | null>(res => c.toBlob(res, 'image/jpeg', 0.85));
    const fd = new FormData();
    fd.append('time', String(v.currentTime));
    fd.append('note', note.trim());
    if (blob) fd.append('frame', blob, 'frame.jpg');
    try {
      const { keyframe } = await api.post<{ keyframe: Keyframe }>(`/api/videos/${cur.id}/keyframes`, fd);
      patchVideo(cur.id, x => ({ ...x, keyframes: [...x.keyframes, keyframe] }));
      setNote(''); setKeyId(keyframe.id);
    } catch (e) { alert(errMsg(e)); }
  }

  async function deleteKeyframe() {
    if (!cur || !key) return;
    try {
      await api.del(`/api/keyframes/${key.id}`);
      patchVideo(cur.id, x => ({ ...x, keyframes: x.keyframes.filter(k => k.id !== key.id) }));
      setKeyId(null);
    } catch (e) { alert(errMsg(e)); }
  }

  async function saveShapes(shapes: Shape[]) {
    if (!cur || !key) return;
    const kid = key.id;
    patchVideo(cur.id, x => ({ ...x, keyframes: x.keyframes.map(k => (k.id === kid ? { ...k, shapes } : k)) }));
    try { await api.patch(`/api/keyframes/${kid}`, { shapes }); } catch (e) { alert(errMsg(e)); }
  }
  const undo = () => { if (key?.shapes.length) { redo.current.push(key.shapes[key.shapes.length - 1]); saveShapes(key.shapes.slice(0, -1)); } };
  const redoShape = () => { const s = redo.current.pop(); if (s && key) saveShapes([...key.shapes, s]); };

  async function addTag(type: string) {
    const v = vref.current;
    if (!cur || !v) return alert(t('Upload or select a video first.'));
    try {
      const { tag } = await api.post<{ tag: Tag }>(`/api/videos/${cur.id}/tags`, { type, time: v.currentTime, playerId: tagPlayer || null });
      patchVideo(cur.id, x => ({ ...x, tags: [...x.tags, tag] }));
    } catch (e) { alert(errMsg(e)); }
  }
  async function delTag(id: string) {
    if (!cur) return;
    try { await api.del(`/api/tags/${id}`); patchVideo(cur.id, x => ({ ...x, tags: x.tags.filter(g => g.id !== id) })); }
    catch (e) { alert(errMsg(e)); }
  }

  const seek = (d: number) => { const v = vref.current; if (v) v.currentTime = Math.max(0, v.currentTime + d); };
  const jump = (time: number, back = 0) => { const v = vref.current; if (v) { v.currentTime = Math.max(0, time - back); v.pause(); } };

  return (
    <div>
      <div className="row">
        {t('My videos')}
        <select style={{ width: 340 }} value={curId} aria-label={t('My videos')} onChange={e => { setCurId(e.target.value); setKeyId(null); setFilterType(''); }}>
          <option value="">{t('— select —')}</option>
          {state.videos.map(v => <option key={v.id} value={v.id}>{v.title}</option>)}
        </select>
        {isCoach && <>
          <button onClick={() => fileInput.current?.click()}>{t('Upload video…')}</button>
          <input ref={fileInput} type="file" accept="video/*,.mkv" multiple hidden onChange={e => upload(e.target.files)} />
          <button className="danger" disabled={!cur} onClick={removeVideo}>{t('Remove from library')}</button>
        </>}
      </div>

      <div className="row top">
        <div style={{ flex: 1, minWidth: 0 }}>
          {/* the server supports HTTP Range requests, so seeking works on large files */}
          <video ref={vref} src={cur ? `/media/video/${cur.id}` : undefined} controls />
          <div className="row">
            <button className="card" onClick={() => seek(-5)}>{t('-5s')}</button>
            <button className="card" onClick={() => seek(5)}>{t('+5s')}</button>
            {isCoach && <>
              <label className="cap" style={{ margin: 0 }} htmlFor="note">{t('Note')}</label>
              <input id="note" style={{ width: 220 }} value={note} onChange={e => setNote(e.target.value)} onKeyDown={e => e.key === 'Enter' && addKeyframe()} />
              <button onClick={addKeyframe}>{t('Add keyframe')}</button>
            </>}
          </div>

          {isCoach && (
            <div className="panel" style={{ marginTop: 8 }}>
              <div className="row" style={{ marginTop: 0 }}>
                <b>{t('Tag a moment')}</b>
                <select style={{ width: 240 }} aria-label={t('Player')} value={tagPlayer} onChange={e => setTagPlayer(e.target.value)}>
                  <option value="">{t('(no player)')}</option>
                  {[...players].sort((a, b) => a.number - b.number).map(p => <option key={p.id} value={p.id}>#{p.number} {p.name}</option>)}
                </select>
              </div>
              <div className="evbtns" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(110px, 1fr))' }}>
                {sport.events.map(e => <button key={e.code} className="card" style={{ padding: '8px 6px' }} onClick={() => addTag(e.code)}>{t(e.label)}</button>)}
              </div>
            </div>
          )}
          {cur && cur.tags.length > 0 && (
            <>
              <div className="row">
                <b>{t('Tagged moments')}</b>
                <select style={{ width: 200 }} aria-label={t('Filter')} value={filterType} onChange={e => setFilterType(e.target.value)}>
                  <option value="">{t('All events')}</option>
                  {sport.events.filter(e => cur.tags.some(x => x.type === e.code)).map(e => <option key={e.code} value={e.code}>{t(e.label)}</option>)}
                </select>
              </div>
              <ul className="list" style={{ maxHeight: 200 }}>
                {tags.map(x => (
                  <li key={x.id} onClick={() => jump(x.time, 3)}>
                    {mmss(x.time)} - {evLabel(x.type)} {who(x.playerId) && <small>· {who(x.playerId)}</small>}
                    {isCoach && <a href="#" aria-label={t('Delete')} style={{ float: 'right', color: 'salmon' }} onClick={e => { e.preventDefault(); e.stopPropagation(); delTag(x.id); }}>✕</a>}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>

        <div style={{ width: 440, flex: 'none', maxWidth: '100%' }}>
          {isCoach ? t('Keyframes - double-click to jump, select to draw') : t('Keyframes - double-click to jump')}
          <ul className="list" style={{ height: 140 }}>
            {keys.map(k => (
              <li key={k.id} className={k.id === keyId ? 'sel' : ''} onClick={() => setKeyId(k.id)} onDoubleClick={() => jump(k.time)}>
                {fmt(k.time)} - {k.note}
              </li>
            ))}
          </ul>
          {isCoach && <>
            <button className="danger block" disabled={!key} onClick={deleteKeyframe}>{t('Delete keyframe')}</button>
            <AnnotationBar s={bar} set={setBar} onUndo={undo} onRedo={redoShape} onClear={() => key && saveShapes([])} />
          </>}
          <AnnotationCanvas image={frame} shapes={key?.shapes ?? NO_SHAPES} height={300} {...bar} readOnly={!isCoach}
            onChange={(_m, s) => { redo.current = []; saveShapes(s); }} />
        </div>
      </div>
    </div>
  );
}
