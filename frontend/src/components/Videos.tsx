import { useEffect, useRef, useState } from 'react';
import AnnotationCanvas from './AnnotationCanvas';
import AnnotationBar, { defaultBar, type BarState } from './AnnotationBar';
import { api, errMsg } from '../lib/api';
import { t } from '../lib/i18n';
import { Select } from './Select';
import { askConfirm, askText } from '../lib/ask';
import MenuButton from './MenuButton';
import { mmss } from '../lib/util';
import type { Keyframe, Shape, Tag, TabProps, VideoItem } from '../lib/types';

const fmt = (s: number) => `${mmss(s)}.${Math.floor((s % 1) * 10)}`;
const NO_SHAPES: Shape[] = [];

export default function Videos({ state, update, isCoach }: TabProps) {
  const { sport, players } = state;
  const vref = useRef<HTMLVideoElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const redo = useRef<Shape[]>([]);
  const creating = useRef<Promise<Keyframe | null> | null>(null);
  const [curId, setCurId] = useState('');
  const [keyId, setKeyId] = useState<string | null>(null);
  const [frame, setFrame] = useState<HTMLImageElement | null>(null);
  const [note, setNote] = useState('');
  const [bar, setBar] = useState<BarState>(defaultBar);
  const [tagPlayer, setTagPlayer] = useState('');
  const [filterType, setFilterType] = useState('');
  const [draw, setDraw] = useState(false);                         // drawing straight on the video
  const [noteEdit, setNoteEdit] = useState('');
  const [vtime, setVtime] = useState(0);
  const [paused, setPaused] = useState(true);
  const [box, setBox] = useState<{ l: number; t: number; w: number; h: number } | null>(null);   // where the picture is inside the <video> element

  const cur = state.videos.find(v => v.id === curId) ?? null;
  const keys = cur ? [...cur.keyframes].sort((a, b) => a.time - b.time) : [];
  const key = keys.find(k => k.id === keyId) ?? null;
  const nearKey = keys.find(k => Math.abs(k.time - vtime) < 0.3) ?? null;   // a drawing made at (about) this moment
  const tags = cur ? [...cur.tags].sort((a, b) => a.time - b.time).filter(x => !filterType || x.type === filterType) : [];
  const evLabel = (code: string) => t(sport.events.find(e => e.code === code)?.label ?? code);
  const who = (id: string | null) => { const p = players.find(x => x.id === id); return p ? `#${p.number} ${p.name}` : ''; };

  const patchVideo = (id: string, fn: (v: VideoItem) => VideoItem) =>
    update(s => ({ ...s, videos: s.videos.map(v => (v.id === id ? fn(v) : v)) }));

  function measure() {
    const v = vref.current;
    if (!v || !v.videoWidth || !v.clientWidth) return setBox(null);
    const s = Math.min(v.clientWidth / v.videoWidth, v.clientHeight / v.videoHeight), w = v.videoWidth * s, h = v.videoHeight * s;
    setBox({ l: (v.clientWidth - w) / 2, t: (v.clientHeight - h) / 2, w, h });
  }
  useEffect(() => {
    const v = vref.current;
    if (!v) return;
    const sync = () => { setVtime(v.currentTime); setPaused(v.paused); };
    const ev = ['timeupdate', 'seeked', 'pause', 'play', 'ended'];
    ev.forEach(x => v.addEventListener(x, sync));
    v.addEventListener('loadedmetadata', measure);
    const ro = new ResizeObserver(measure); ro.observe(v);
    return () => { ev.forEach(x => v.removeEventListener(x, sync)); v.removeEventListener('loadedmetadata', measure); ro.disconnect(); };
  }, []);
  useEffect(() => { setDraw(false); setBox(null); setVtime(0); setPaused(true); }, [curId]);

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
    if (!cur || !(await askConfirm(t('Remove "{0}" and its keyframes?', cur.title), { danger: true }))) return;
    try {
      await api.del(`/api/videos/${cur.id}`);
      update(s => ({ ...s, videos: s.videos.filter(v => v.id !== cur.id) }));
      setCurId(''); setKeyId(null);
    } catch (e) { alert(errMsg(e)); }
  }

  /** Grab the current video frame and store it as a keyframe; returns it (null when it failed). */
  async function makeKeyframe(): Promise<Keyframe | null> {
    const v = vref.current;
    if (!cur || !v) { alert(t('Upload or select a video first.')); return null; }
    if (!v.videoWidth) { alert(t('The video is not ready yet (or this browser cannot play the format).')); return null; }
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
      return keyframe;
    } catch (e) { alert(errMsg(e)); return null; }
  }
  const addKeyframe = () => { makeKeyframe(); };

  function startDrawing() {
    const v = vref.current;
    if (!cur || !v) return alert(t('Upload or select a video first.'));
    v.pause(); setDraw(true);
    if (bar.tool === 'Select') setBar({ ...bar, tool: 'Free' });          // the pen, so the first stroke draws something
    if (nearKey) setKeyId(nearKey.id);
  }
  /** a stroke on the video: it belongs to the keyframe at this moment (created on the first stroke) */
  async function drawOnVideo(shapes: Shape[]) {
    let k = nearKey;
    if (!k) {                                             // several quick strokes share one new keyframe
      creating.current ??= makeKeyframe().finally(() => { creating.current = null; });
      k = await creating.current; if (!k) return;
    }
    setKeyId(k.id); redo.current = [];
    saveShapes(shapes, k.id);
  }

  useEffect(() => { setNoteEdit(key?.note ?? ''); }, [key?.id, key?.note]);
  async function saveNote() {
    if (!cur || !key) return;
    const text = noteEdit.trim();
    if (text === key.note) return;
    patchVideo(cur.id, x => ({ ...x, keyframes: x.keyframes.map(k => (k.id === key.id ? { ...k, note: text } : k)) }));
    try { await api.patch(`/api/keyframes/${key.id}`, { note: text }); } catch (e) { alert(errMsg(e)); }
  }

  async function deleteKeyframe() {
    if (!cur || !key) return;
    try {
      await api.del(`/api/keyframes/${key.id}`);
      patchVideo(cur.id, x => ({ ...x, keyframes: x.keyframes.filter(k => k.id !== key.id) }));
      setKeyId(null);
    } catch (e) { alert(errMsg(e)); }
  }

  async function saveShapes(shapes: Shape[], id?: string) {
    const kid = id ?? key?.id;
    if (!cur || !kid) return;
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

  async function renameVideo() {
    if (!cur) return;
    const title = ((await askText(t('Video name'), cur.title)) ?? '').trim();
    if (!title || title === cur.title) return;
    try { const r = await api.patch<{ title: string }>(`/api/videos/${cur.id}`, { title }); patchVideo(cur.id, x => ({ ...x, title: r.title })); }
    catch (e) { alert(errMsg(e)); }
  }
  const seek = (d: number) => { const v = vref.current; if (v) v.currentTime = Math.max(0, v.currentTime + d); };
  const jump = (time: number, back = 0) => { const v = vref.current; if (v) { v.currentTime = Math.max(0, time - back); v.pause(); } };

  return (
    <div>
      <div className="row toolbar">
        {t('My videos')}
        <Select style={{ width: 340 }} value={curId} aria-label={t('My videos')} onChange={e => { setCurId(e.target.value); setKeyId(null); setFilterType(''); }}>
          <option value="">{t('— select —')}</option>
          {state.videos.map(v => <option key={v.id} value={v.id}>{v.title}</option>)}
        </Select>
        {isCoach && <>
          <button onClick={() => fileInput.current?.click()}>{t('Upload video…')}</button>
          <input ref={fileInput} type="file" accept="video/*,.mkv" multiple hidden onChange={e => upload(e.target.files)} />
          <MenuButton label={t('Video')} icon="🎞" items={[
            { icon: '✎', label: t('Rename video'), onClick: renameVideo, disabled: !cur },
            { icon: '🗑', label: t('Remove from library'), onClick: removeVideo, disabled: !cur, danger: true },
          ]} />
        </>}
      </div>

      <div className="row top">
        <div style={{ flex: 1, minWidth: 0 }}>
          {/* the server supports HTTP Range requests, so seeking works on large files */}
          <div style={{ position: 'relative' }}>
            <video ref={vref} src={cur ? `/media/video/${cur.id}` : undefined} controls={!draw} playsInline />
            {box && (draw || (paused && nearKey && nearKey.shapes.length > 0)) && (
              <div className="vover" style={{ left: box.l, top: box.t, width: box.w, height: box.h, pointerEvents: draw && isCoach ? 'auto' : 'none' }}>
                <AnnotationCanvas plain fill image={null} shapes={nearKey?.shapes ?? NO_SHAPES} {...bar} readOnly={!isCoach || !draw}
                  onChange={(_m, sh) => drawOnVideo(sh)} />
              </div>
            )}
          </div>
          {draw && isCoach && (
            <>
              <small style={{ color: "var(--muted)" }}>{t('Pick a tool and draw straight on the picture. Each moment you draw on becomes a keyframe.')}</small>
              <AnnotationBar s={bar} set={setBar} onUndo={undo} onRedo={redoShape} onClear={() => key && saveShapes([])} />
            </>
          )}
          {draw && (
            <div className="row">
              <button className="good" onClick={() => { const v = vref.current; if (v) (v.paused ? v.play() : v.pause()); }}>{paused ? t('Play') : t('Pause')}</button>
              <button className="card" onClick={() => seek(-0.1)}>{t('-0.1s')}</button>
              <button className="card" onClick={() => seek(0.1)}>{t('+0.1s')}</button>
              <input type="range" aria-label={t('Position')} min={0} max={Math.max(1, vref.current?.duration || 1)} step={0.05} value={vtime} style={{ flex: 1, minWidth: 120 }}
                onChange={e => { const v = vref.current; if (v) v.currentTime = Number(e.target.value); }} />
              <small className="mono">{fmt(vtime)}</small>
            </div>
          )}
          <div className="row">
            <button className="card" onClick={() => seek(-5)}>{t('-5s')}</button>
            <button className="card" onClick={() => seek(5)}>{t('+5s')}</button>
            {isCoach && <button className={draw ? 'on' : 'card'} onClick={() => (draw ? setDraw(false) : startDrawing())}>{draw ? t('Done drawing') : t('Draw on the video')}</button>}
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
                <Select style={{ width: 240 }} aria-label={t('Player')} value={tagPlayer} onChange={e => setTagPlayer(e.target.value)}>
                  <option value="">{t('(no player)')}</option>
                  {[...players].sort((a, b) => a.number - b.number).map(p => <option key={p.id} value={p.id}>#{p.number} {p.name}</option>)}
                </Select>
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
                <Select style={{ width: 200 }} aria-label={t('Filter')} value={filterType} onChange={e => setFilterType(e.target.value)}>
                  <option value="">{t('All events')}</option>
                  {sport.events.filter(e => cur.tags.some(x => x.type === e.code)).map(e => <option key={e.code} value={e.code}>{t(e.label)}</option>)}
                </Select>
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
            <div className="row" style={{ marginTop: 4 }}>
              <input aria-label={t('Keyframe note')} style={{ flex: 1, minWidth: 0 }} disabled={!key} placeholder={t('Note of the selected keyframe')} value={noteEdit}
                maxLength={200} onChange={e => setNoteEdit(e.target.value)} onKeyDown={e => e.key === 'Enter' && saveNote()} onBlur={saveNote} />
              <button disabled={!key || noteEdit.trim() === (key?.note ?? '')} onClick={saveNote}>{t('Save note')}</button>
            </div>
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
