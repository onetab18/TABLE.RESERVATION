import { useState } from 'react';
import { api, useApi } from './api';
import { datetimeText, displayDate, displayTime, ErrorMessage, Field, Loading, Modal, Pager, Status } from './ui';

function useFilters(initial = {}) {
  const [values, set] = useState({ ...initial, page: 1 });
  return [values, (key, value) => set(old => ({ ...old, [key]: value, page: key === 'page' ? value : 1 }))];
}

export function Bookings({ staff }) {
  const [filters, update] = useFilters({ sort: staff ? 'start_time' : '-start_time' });
  const [revision, refresh] = useState(0);
  const [dialog, open] = useState(null);
  const rows = useApi('/bookings', filters, revision);
  const statuses = useApi('/booking-statuses');
  const zones = useApi(staff ? '/zones' : null);
  const tables = useApi(staff ? '/tables' : null, { zone_id: filters.zone_id });
  const options = (booking) => {
    const status = booking.status.code;
    const before = Date.now() < +new Date(booking.start_time);
    const canCancel = status === 'pending' || (status === 'confirmed' && (staff ? before : Date.now() <= +new Date(booking.start_time) - 7200000));
    return <div className="row-actions">
      <button className="text-button" onClick={() => open({ type: 'history', booking })}>История</button>
      {staff && status === 'pending' && before && <button className="text-button" onClick={() => open({ type: 'confirm', booking })}>Подтвердить</button>}
      {canCancel && <button className="text-button danger" onClick={() => open({ type: 'cancel', booking })}>Отменить</button>}
      {staff && status === 'confirmed' && !before && <button className="text-button" onClick={() => open({ type: 'complete', booking })}>Завершить</button>}
      {!staff && status === 'completed' && !booking.has_review && Date.now() <= +new Date(booking.end_time) + 14 * 86400000
        && <button className="text-button" onClick={() => open({ type: 'review', booking })}>Оставить отзыв</button>}
    </div>;
  };

  return <section>
    <div className="page-heading"><h1>{staff ? 'Панель менеджера' : 'Мои брони'}</h1></div>
    <div className="card padded filters">
      <Field label="Статус"><select value={filters.status ?? ''} onChange={event => update('status', event.target.value)}>
        <option value="">Все статусы</option>{statuses.data?.map(item => <option key={item.id} value={item.code}>{item.name}</option>)}
      </select></Field>
      {staff && <>
        <Field label="Дата"><input type="date" value={filters.date ?? ''} onChange={event => update('date', event.target.value)} /></Field>
        <Field label="Зона"><select value={filters.zone_id ?? ''} onChange={event => { update('zone_id', event.target.value); update('table_id', ''); }}>
          <option value="">Все зоны</option>{zones.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></Field>
        <Field label="Столик"><select value={filters.table_id ?? ''} onChange={event => update('table_id', event.target.value)}>
          <option value="">Все столики</option>{tables.data?.map(item => <option key={item.id} value={item.id}>Столик № {item.number}</option>)}
        </select></Field>
        <Field label="ID гостя"><input type="number" min={1} placeholder="Все гости" value={filters.user_id ?? ''} onChange={event => update('user_id', event.target.value)} /></Field>
      </>}
      <Field label="Сортировка"><select value={filters.sort} onChange={event => update('sort', event.target.value)}>
        <option value="start_time">Сначала ранние</option><option value="-start_time">Сначала поздние</option>
      </select></Field>
    </div>
    <div className="card padded list-card">
      <Loading state={rows} />
      {rows.data && !rows.data.items.length && <div className="empty"><p>Брони не найдены</p>{!staff && <a className="button secondary" href="#hall">Выбрать столик</a>}</div>}
      {rows.data?.items.length > 0 && <div className="table-scroll"><table>
        <thead><tr><th>Визит</th><th>Столик</th>{staff && <th>Гость</th>}<th>Статус</th><th>Действия</th></tr></thead>
        <tbody>{rows.data.items.map(booking => <tr key={booking.id}>
          <td><strong>{displayDate.format(new Date(booking.start_time))}</strong><small>{displayTime.format(new Date(booking.start_time))}–{displayTime.format(new Date(booking.end_time))} МСК</small>{booking.comment && <small className="user-text">{booking.comment}</small>}</td>
          <td><strong>№ {booking.table.number} · {booking.table.zone.name}</strong><small>Гостей: {booking.guests_count}</small></td>
          {staff && <td><strong>{booking.user.full_name}</strong><small>{booking.user.phone} · ID {booking.user.id}</small></td>}
          <td><Status status={booking.status} /></td><td>{options(booking)}</td>
        </tr>)}</tbody>
      </table></div>}
      <Pager data={rows.data} setPage={page => update('page', page)} />
    </div>
    {dialog?.type === 'history' && <History booking={dialog.booking} onClose={() => open(null)} />}
    {dialog && dialog.type !== 'history' && <BookingAction action={dialog} staff={staff} onClose={() => open(null)}
      onDone={() => { open(null); refresh(revision + 1); }} />}
  </section>;
}

function History({ booking, onClose }) {
  const history = useApi('/bookings/' + booking.id + '/history');
  return <Modal title={'История брони № ' + booking.id} onClose={onClose}>
    <Loading state={history} />
    {history.data && <ol className="history">{history.data.map(item => <li key={item.id}>
      <div className="actions">{item.old_status && <><Status status={item.old_status} /><span aria-hidden="true">→</span></>}
        <Status status={item.new_status} /></div>
      <small>{datetimeText(item.changed_at)} · {item.changed_by?.full_name ?? 'Система'}</small>
      {item.comment && <p className="user-text">{item.comment}</p>}
    </li>)}</ol>}
  </Modal>;
}

function BookingAction({ action, staff, onClose, onDone }) {
  const { type, booking } = action;
  const [state, set] = useState({});
  const [text, setText] = useState('');
  const [rating, setRating] = useState(5);
  const titles = { review: 'Оставить отзыв', cancel: 'Отменить бронь', confirm: 'Подтвердить бронь', complete: 'Завершить бронь' };
  const submit = async event => {
    event.preventDefault();
    set({ busy: true });
    try {
      if (type === 'cancel' && !staff && !text.trim()) {
        set({ error: { message: 'Укажите причину отмены', details: { reason: 'Обязательное поле' } } });
        return;
      }
      const body = { review: { rating, text: text || null }, cancel: { reason: text || null }, confirm: { comment: text || null } }[type];
      await api('/bookings/' + booking.id + '/' + type, { method: type === 'review' ? 'POST' : 'PATCH', body });
      onDone();
    } catch (error) {
      set({ error });
    }
  };

  return <Modal title={titles[type]} onClose={onClose}>
    <p className="muted">Столик № {booking.table.number} · {datetimeText(booking.start_time)} МСК</p>
    <form className="form-stack" onSubmit={submit}>
      {type === 'review' && <Field label="Оценка" error={state.error?.details?.rating}>
        <select value={rating} onChange={event => setRating(Number(event.target.value))}>
          {[5, 4, 3, 2, 1].map(score => <option key={score} value={score}>{score} из 5</option>)}
        </select></Field>}
      {type !== 'complete' && <Field label={type === 'cancel' ? 'Причина отмены' : type === 'review' ? 'Текст отзыва' : 'Комментарий'}
        error={state.error?.details?.[{ cancel: 'reason', review: 'text', confirm: 'comment' }[type]]}>
        <textarea rows={3} value={text} onChange={event => setText(event.target.value)} maxLength={type === 'review' ? 1000 : 255} />
      </Field>}
      <ErrorMessage error={state.error} />
      <button className="button primary wide" disabled={state.busy}>{type === 'review' ? 'Опубликовать отзыв' : titles[type]}</button>
    </form>
  </Modal>;
}

export function Reviews({ user }) {
  const admin = user?.role === 'admin';
  const [filters, update] = useFilters();
  const [revision, refresh] = useState(0);
  const [state, set] = useState({});
  const reviews = useApi('/reviews', filters, revision);
  async function moderate(review) {
    set({ busy: review.id });
    try {
      await api('/reviews/' + review.id + '/hide', { method: 'PATCH', body: { is_hidden: !review.is_hidden } });
      set({});
      refresh(revision + 1);
    } catch (error) { set({ error }); }
  }

  return <section>
    <div className="page-heading"><h1>Отзывы гостей</h1></div>
    <div className="card padded filters">
      <div className="average"><strong>{reviews.data?.average_rating?.toLocaleString('ru-RU') ?? '—'}</strong><span>Средняя оценка из 5</span></div>
      <Field label="Оценка"><select value={filters.rating ?? ''} onChange={event => update('rating', event.target.value)}>
        <option value="">Все оценки</option>{[5, 4, 3, 2, 1].map(rating => <option key={rating}>{rating}</option>)}
      </select></Field>
      {admin && <label className="checkbox"><input type="checkbox" checked={Boolean(filters.include_hidden)} onChange={event => update('include_hidden', event.target.checked)} /> Показывать скрытые</label>}
    </div>
    <Loading state={reviews} /><ErrorMessage error={state.error} />
    {reviews.data && !reviews.data.items.length && <p className="card padded empty">Отзывы не найдены</p>}
    <div className="review-grid">{reviews.data?.items.map(review => <article key={review.id} className="card padded">
      <div className="review-head"><strong>{review.author}</strong><span className="stars" aria-label={review.rating + ' из 5'}>{'★'.repeat(review.rating)}{'☆'.repeat(5 - review.rating)}</span></div>
      <small className="muted">{displayDate.format(new Date(review.created_at))}{review.is_hidden ? ' · Скрыт' : ''}</small>
      {review.text && <p className="user-text">{review.text}</p>}
      {admin && <button className="text-button" disabled={state.busy === review.id} onClick={() => moderate(review)}>{review.is_hidden ? 'Показать отзыв' : 'Скрыть отзыв'}</button>}
    </article>)}</div>
    <Pager data={reviews.data} setPage={page => update('page', page)} />
  </section>;
}

export function Users({ user }) {
  const [filters, update] = useFilters();
  const [revision, refresh] = useState(0);
  const [state, set] = useState({});
  const users = useApi('/users', filters, revision);
  const roles = useApi('/roles');

  async function save(id, operation, body) {
    set({ busy: id });
    try {
      await api('/users/' + id + '/' + operation, { method: 'PATCH', body });
      set({});
      refresh(revision + 1);
    } catch (error) { set({ error }); }
  }

  return <section>
    <div className="page-heading"><h1>Пользователи</h1></div>
    <div className="card padded filters">
      <Field label="Поиск"><input type="search" placeholder="ФИО, e-mail или телефон" value={filters.search ?? ''} onChange={event => update('search', event.target.value)} /></Field>
      <Field label="Роль"><select value={filters.role ?? ''} onChange={event => update('role', event.target.value)}>
        <option value="">Все роли</option>{roles.data?.map(role => <option key={role.id} value={role.code}>{role.name}</option>)}
      </select></Field>
      <Field label="Доступ"><select value={filters.is_blocked ?? ''} onChange={event => update('is_blocked', event.target.value)}>
        <option value="">Все пользователи</option><option value="false">Активные</option><option value="true">Заблокированные</option>
      </select></Field>
    </div>
    <div className="card padded list-card">
      <Loading state={users} /><ErrorMessage error={state.error} />
      {users.data && !users.data.items.length && <p className="empty">Пользователи не найдены</p>}
      {users.data?.items.length > 0 && <div className="table-scroll"><table>
        <thead><tr><th>Пользователь</th><th>Роль</th><th>Доступ</th></tr></thead>
        <tbody>{users.data.items.map(item => <tr key={item.id}>
          <td><strong>{item.full_name}</strong><small>{item.email} · {item.phone} · ID {item.id}</small></td>
          <td><select aria-label={'Роль: ' + item.full_name} disabled={item.id === user.id || state.busy === item.id} value={item.role}
            onChange={event => save(item.id, 'role', { role: event.target.value })}>
            {roles.data?.map(role => <option key={role.id} value={role.code}>{role.name}</option>)}
          </select></td>
          <td><button className={'text-button ' + (item.is_blocked ? '' : 'danger')} disabled={item.id === user.id || state.busy === item.id}
            onClick={() => save(item.id, 'block', { is_blocked: !item.is_blocked })}>{item.is_blocked ? 'Разблокировать' : 'Заблокировать'}</button></td>
        </tr>)}</tbody>
      </table></div>}
      <Pager data={users.data} setPage={page => update('page', page)} />
    </div>
  </section>;
}
