import { Children, cloneElement, isValidElement, useEffect, useId, useRef } from 'react';

const glyphs = {
  calendar: 'M8 3v4m8-4v4M4 10h16M6 5h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z',
  time: 'M12 7v5l3 2m6-2a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.9M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Zm4-4a4 4 0 0 1 0 8',
  pin: 'M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Zm-5 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  layout: 'M4 4h16v16H4zm0 7h16m-9 0v9',
  star: 'm12 3 2.8 5.7 6.2.9-4.5 4.4 1 6.2-5.5-2.9-5.5 2.9 1-6.2L3 9.6l6.2-.9Z',
  user: 'M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  close: 'm6 6 12 12M18 6 6 18',
  eye: 'M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  eyeOff: 'm3 3 18 18M10.5 6.1 12 6c6.4 0 10 6 10 6a15 15 0 0 1-3.4 3.5M6.3 7.7A15 15 0 0 0 2 12s3.6 6 10 6c1.4 0 2.7-.3 3.9-.8',
  info: 'M12 11v5m0-8h.01m9 4a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  lock: 'M7 10V7a5 5 0 0 1 10 0v3M5 10h14v11H5z',
};

export function Icon({ name, size = 18 }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={glyphs[name]} /></svg>;
}

export function Field({ label, error, icon, action, children }) {
  const id = useId();
  return <div className="field">
    <label htmlFor={id} className="field-label">{icon && <Icon name={icon} size={16} />}{label}</label>
    {Children.map(children, child => {
      if (!isValidElement(child) || !['input', 'textarea', 'select'].includes(child.type)) return child;
      const control = cloneElement(child, { id, 'aria-invalid': error ? true : undefined, 'aria-describedby': error ? id + '-error' : undefined });
      return action ? <div className="field-control-with-action">{control}{action}</div> : control;
    })}
    {error && <span id={id + '-error'} className="field-error" role="alert">{error}</span>}
  </div>;
}

export function ErrorMessage({ error }) {
  return error ? <p className="error-message" role="alert">{error.message}</p> : null;
}

export function Loading({ state }) {
  if (state.loading) return <p className="muted" role="status">Загрузка…</p>;
  return <ErrorMessage error={state.error} />;
}

export function Modal({ title, children, onClose }) {
  const dialog = useRef(null);
  useEffect(() => {
    dialog.current.showModal();
  }, []);
  return <dialog ref={dialog} onCancel={event => { event.preventDefault(); onClose(); }} aria-label={title}>
    <div className="modal-head"><h2>{title}</h2><button className="icon-button" type="button" aria-label="Закрыть" onClick={onClose}><Icon name="close" /></button></div>
    {children}
  </dialog>;
}

export function Pager({ data, setPage }) {
  if (!data || data.total <= data.per_page) return null;
  const pages = Math.ceil(data.total / data.per_page);
  return <nav className="pager" aria-label="Страницы">
    <button className="button secondary" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)}>Назад</button>
    <span>{data.page} из {pages}</span>
    <button className="button secondary" disabled={data.page >= pages} onClick={() => setPage(data.page + 1)}>Далее</button>
  </nav>;
}

export const displayDate = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow', day: 'numeric', month: 'long', year: 'numeric',
});
export const displayTime = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow', hour: '2-digit', minute: '2-digit',
});

export const datetimeText = value => displayDate.format(new Date(value)) + ', ' + displayTime.format(new Date(value));

export function Status({ status }) {
  return <span className={'status ' + status.code}>{status.name}</span>;
}
