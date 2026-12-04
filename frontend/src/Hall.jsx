import { useRef, useState } from 'react';
import { api, useApi } from './api';
import { displayDate, displayTime, ErrorMessage, Field, Icon, Loading, Modal } from './ui';

const zoneColors = ['window', 'main-room', 'terrace', 'vip'];
const layoutWidth = 1000;
const layoutHeight = 600;
const plural = new Intl.PluralRules('ru');
const formatTime = minutes => String(Math.floor(minutes / 60)).padStart(2, '0') + ':' + String(minutes % 60).padStart(2, '0');
const seatLabel = seats => seats + ' ' + ({ one: 'место', few: 'места' }[plural.select(seats)] ?? 'мест');

function reservationTime(date, minutes) {
  return date + 'T' + formatTime(minutes) + ':00+03:00';
}

function moscowDay(date) {
  const values = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Moscow', year: 'numeric', month: '2-digit', day: '2-digit' });
  return values.format(date);
}

function firstSlot() {
  const earliest = new Date(Date.now() + 3600000);
  const [hours, minutes] = displayTime.format(earliest).split(':').map(Number);
  const next = Math.max(600, Math.ceil((hours * 60 + minutes + 1) / 30) * 30);
  return next <= 1320 ? { date: moscowDay(earliest), start: next }
    : { date: moscowDay(new Date(earliest.getTime() + 86400000)), start: 600 };
}

export function FloorMap({ data, selected, onSelect, onMove, canSelect }) {
  const [drag, setDrag] = useState(null);
  const dragging = useRef(null);
  const suppressed = useRef(null);
  const map = useRef(null);
  const colors = new Map(data.zones.map((zone, index) => [zone.id, zoneColors[index % zoneColors.length]]));
  const rendered = data.tables.map(table => drag?.id === table.id ? { ...table, pos_x: drag.x, pos_y: drag.y } : table);
  const width = Math.max(data.hall?.width ?? layoutWidth, ...data.tables.map(t => t.pos_x + t.width + 20));
  const height = Math.max(data.hall?.height ?? layoutHeight, ...data.tables.map(t => t.pos_y + t.height + 20));

  function startDrag(event, table) {
    if (!onMove || event.button !== 0) return;
    const rect = map.current.getBoundingClientRect();
    const scale = width / rect.width;
    dragging.current = { id: table.id, clickX: event.clientX, clickY: event.clientY, scale, table };
  }

  function moveDrag(event) {
    const active = dragging.current;
    if (!active) return;
    const dx = event.clientX - active.clickX;
    const dy = event.clientY - active.clickY;
    if (!active.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
    if (!active.moved) event.currentTarget.setPointerCapture(event.pointerId);
    active.moved = true;
    active.x = Math.max(0, Math.min(width - active.table.width, Math.round(active.table.pos_x + dx * active.scale)));
    active.y = Math.max(0, Math.min(height - active.table.height, Math.round(active.table.pos_y + dy * active.scale)));
    setDrag(active && { id: active.id, x: active.x, y: active.y });
  }

  function endDrag(event, commit) {
    const active = dragging.current;
    dragging.current = null;
    setDrag(null);
    if (commit && active?.moved) {
      suppressed.current = active.id;
      setTimeout(() => { suppressed.current = null; }, 250);
      onMove(active.table, active.x, active.y);
    }
  }

  return <div className="map-scroll" tabIndex={0} aria-label="Интерактивная схема зала">
    <div className="floor-map" ref={map} style={{ aspectRatio: width + ' / ' + height }}
      onPointerMove={moveDrag} onPointerUp={event => endDrag(event, true)} onPointerCancel={event => endDrag(event, false)}
      onPointerLeave={() => { if (!dragging.current?.moved) dragging.current = null; }}>
      {data.zones.map(zone => {
        const members = data.tables.filter(table => table.zone_id === zone.id && table.is_active !== false);
        if (!members.length) return null;
        const x = Math.max(7, Math.min(...members.map(table => table.pos_x)) - 26);
        const y = Math.max(7, Math.min(...members.map(table => table.pos_y)) - 47);
        const right = Math.min(width - 7, Math.max(...members.map(table => table.pos_x + table.width)) + 27);
        const bottom = Math.min(height - 7, Math.max(...members.map(table => table.pos_y + table.height)) + 22);
        return <div key={zone.id} className={'map-zone ' + colors.get(zone.id)}
          style={{ left: (x / width * 100) + '%', top: (y / height * 100) + '%', width: ((right - x) / width * 100) + '%', height: ((bottom - y) / height * 100) + '%' }}>
          <span>{zone.name}</span>
        </div>;
      })}
      <div className="map-entrance" aria-hidden="true">Вход</div>
      {rendered.map(table => {
        const zone = data.zones.find(item => item.id === table.zone_id);
        let state = 'available';
        if (table.is_active === false || zone?.is_active === false) state = 'closed';
        else if (table.is_available === false) state = 'occupied';
        else if (table.fits === false) state = 'small-table';
        else if (table.is_available === null) state = 'neutral';
        const label = { available: 'Свободен', occupied: 'Занят', 'small-table': 'Мало мест', neutral: 'Без проверки', closed: 'Неактивен' }[state];
        const description = 'Столик ' + table.number + ', ' + seatLabel(table.seats) + ', ' + (zone?.name ?? '') + (onMove ? '' : ', ' + label);
        return <button type="button" className={'map-table ' + table.shape + ' ' + state + (selected === table.id ? ' selected' : '')}
          key={table.id} title={description} aria-label={description} aria-pressed={selected === table.id}
          aria-disabled={!onMove && !canSelect(table)} style={{
            left: (table.pos_x / width * 100) + '%', top: (table.pos_y / height * 100) + '%',
            width: (table.width / width * 100) + '%', height: (table.height / height * 100) + '%',
          }} onPointerDown={event => startDrag(event, table)} onClick={() => {
            if (suppressed.current !== table.id && (onMove || canSelect(table))) onSelect(table);
          }}>
          <strong>{table.number}</strong><small>{seatLabel(table.seats)}</small>
        </button>;
      })}
    </div>
  </div>;
}

export function Hall({ user, onLogin, onBooked }) {
  const [first] = useState(firstSlot);
  const [date, setDate] = useState(first.date);
  const [start, setStart] = useState(first.start);
  const [duration, setDuration] = useState(Math.min(120, 1380 - first.start));
  const [guests, setGuests] = useState(2);
  const [zone, setZone] = useState('');
  const [selectedId, select] = useState(null);
  const [booking, setBooking] = useState(false);
  const [revision, refresh] = useState(0);
  const [notice, setNotice] = useState('');
  const startTime = date ? reservationTime(date, start) : null;
  const endTime = date ? reservationTime(date, start + duration) : null;
  const zones = useApi('/zones');
  const hall = useApi('/hall/scheme', { start_time: startTime, end_time: endTime, guests_count: guests || null, zone_id: zone }, revision);
  const selected = hall.data?.tables.find(table => table.id === selectedId);
  const selectedZone = hall.data?.zones.find(item => item.id === selected?.zone_id);
  const free = hall.data?.tables.filter(table => table.is_available === true && table.fits).length;
  const canBook = !user || user.role === 'guest';
  const times = Array.from({ length: 25 }, (_, index) => 600 + index * 30);
  const durations = [60, 90, 120, 150, 180, 210, 240].filter(minutes => start + minutes <= 1380);

  function change(update, value) {
    select(null);
    setNotice('');
    update(value);
  }

  function setStartTime(value) {
    change(setStart, value);
    setDuration(Math.min(duration, 1380 - value));
  }

  return <>
    <div className="page-heading hall-heading">
      <div><h1>Забронировать столик</h1><p>Выберите время визита и столик на схеме зала.</p></div>
      <span className="hours"><Icon name="time" size={17} />10:00–23:00 по Москве</span>
    </div>
    <div className="hall-grid">
      <section className="card map-card" aria-labelledby="map-title">
        <div className="map-header"><div><h2 id="map-title">Схема зала</h2><p>{hall.data?.zones.map(item => item.name).join(' · ') || 'Расположение столиков'}</p></div>
          {free !== undefined && startTime && <span className="availability-count"><i />Свободно: {free}</span>}
        </div>
        {hall.data ? <FloorMap data={hall.data} selected={selectedId} onSelect={table => { select(table.id); setNotice(''); }}
          canSelect={table => table.is_available === true && table.fits && Boolean(guests)} />
          : <div className="map-placeholder"><Loading state={hall} /></div>}
        {hall.data && !hall.data.tables.length && <p className="muted map-empty">В этой зоне пока нет столиков.</p>}
        <div className="legend" aria-label="Легенда">
          <span><i className="available" />Свободен</span><span><i className="occupied" />Занят</span>
          <span><i className="small-table" />Мало мест</span><span><i className="selected" />Выбран</span>
        </div>
      </section>
      <aside className="card booking-panel" aria-label="Параметры бронирования">
        <h2>Параметры визита</h2>
        <div className="form-stack">
          <Field label="Дата" icon="calendar"><input aria-label="Дата" type="date" min={moscowDay(new Date())}
            max={moscowDay(new Date(Date.now() + 30 * 86400000))} value={date} onChange={event => change(setDate, event.target.value)} /></Field>
          <div className="two-fields">
            <Field label="Начало" icon="time"><select value={start} onChange={event => setStartTime(Number(event.target.value))}>
              {times.map(minutes => <option value={minutes} key={minutes}>{formatTime(minutes)}</option>)}
            </select></Field>
            <Field label="Окончание"><select value={duration} onChange={event => change(setDuration, Number(event.target.value))}>
              {durations.map(minutes => <option value={minutes} key={minutes}>{formatTime(start + minutes)}</option>)}
            </select></Field>
          </div>
          <Field label="Количество гостей" icon="users"><select value={guests} onChange={event => change(setGuests, Number(event.target.value))}>
            {Array.from({ length: 20 }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}</option>)}
          </select></Field>
          <Field label="Зона" icon="pin"><select value={zone} onChange={event => change(setZone, event.target.value)}>
            <option value="">Все зоны</option>{zones.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></Field>
          <ErrorMessage error={zones.error} />
        </div>
        <div className="selection-summary">
          <div className="summary-icon"><Icon name="layout" size={19} /></div>
          <div><strong>{selected ? 'Столик № ' + selected.number : 'Столик не выбран'}</strong>
            <p>{selected ? selectedZone?.name + ' · ' + seatLabel(selected.seats) : 'Нажмите на свободный столик на схеме'}</p></div>
        </div>
        {notice && <p className="error-message" role="status">{notice}</p>}
        {canBook && <button className="button primary wide" disabled={!selected || !startTime} onClick={() => user ? setBooking(true) : onLogin()}>
          {user ? 'Забронировать' : 'Войти и забронировать'}<Icon name="arrow" /></button>}
      </aside>
    </div>
    {booking && selected && <BookingForm table={selected} zone={selectedZone} start={startTime} end={endTime} guests={guests}
      onClose={() => setBooking(false)} onBooked={onBooked} onConflict={message => {
        setBooking(false); select(null); refresh(revision + 1); setNotice(message + '. Схема зала обновлена.');
      }} />}
  </>;
}

function BookingForm({ table, zone, start, end, guests, onClose, onBooked, onConflict }) {
  const [comment, setComment] = useState('');
  const [state, set] = useState({});
  const day = displayDate.format(new Date(start));
  const interval = displayTime.format(new Date(start)) + '–' + displayTime.format(new Date(end));
  return <Modal title="Оформление брони" onClose={onClose}>
    <dl className="booking-facts">
      <div><dt>Столик</dt><dd>№ {table.number} · {zone?.name}</dd></div>
      <div><dt>Дата</dt><dd>{day}</dd></div>
      <div><dt>Время</dt><dd>{interval}</dd></div>
      <div><dt>Количество гостей</dt><dd>{guests}</dd></div>
    </dl>
    <form className="form-stack" onSubmit={async event => {
      event.preventDefault();
      set({ busy: true });
      try {
        await api('/bookings', { method: 'POST', body: { table_id: table.id, start_time: start, end_time: end, guests_count: guests, comment: comment || null } });
        onBooked();
      } catch (error) {
        if (error.code === 'TABLE_NOT_AVAILABLE') onConflict(error.message);
        else set({ error });
      }
    }}>
      <Field label="Комментарий к брони" error={state.error?.details?.comment}><textarea rows={3} maxLength={500}
        placeholder="Например, нужен детский стул" value={comment} onChange={event => setComment(event.target.value)} /></Field>
      <ErrorMessage error={state.error} />
      <button className="button primary wide" disabled={state.busy}>Подтвердить бронь<Icon name="arrow" /></button>
    </form>
  </Modal>;
}
